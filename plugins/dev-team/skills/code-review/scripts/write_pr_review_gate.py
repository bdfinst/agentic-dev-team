#!/usr/bin/env python3
"""Write `.claude/memory/.pr-review-passed`, or refuse to, from evidence.

`/code-review` step 9 calls this instead of writing the gate file by hand,
so the model that ran the review does not certify it. Who decides each
condition:

- **Review outcome** (`--overall`, `--escalated`): `--overall` is the review's
  own aggregated result, and `fail` refuses. A fix-loop escalation comes from
  the round ledger (`.claude/memory/review-round-state.json`, kept by
  `finding_signature.py`): this branch's ledger whose last round did not
  converge refuses, without any flag. The ledger cannot show an exit because
  the same issues persist (it records that round as converged), so the caller
  passes `--escalated` for that one. A last round with no `reason` refuses
  only from round 2 on: a round-1 ledger with no reason is a review that never
  entered the fix loop (report-only), not an escalation. `--escalated` can
  only make the check stricter. A ledger that is absent, malformed, empty, 24 h
  old or older, has no usable start time, or is for another changeset is no
  evidence, and `--escalated` decides. The ledger is not read when the doc-only
  exemption passes the whole branch diff: that path stops before round 1, so it
  has no round of its own. The exemption then holds for that content, even if a
  forced review of it reached the round cap; `--escalated` still refuses.
- **Branch-diff hash**: computed here, the same way the PR hook does.
- **Dispatch failures, recency, lens-roster coverage, doc-only exemption**:
  read from the dispatch ledger by `hooks/lib/pr_review_evidence.py`, the
  evidence check the PR hook applies too. The roster is recomputed from the
  diff, never taken from the orchestrator.

Exit 0: the gate file holds the branch-diff hash. Exit 1: refused, with the
reason on stderr; any gate file from an earlier review is removed, so a
refused review never leaves a gate the PR hook could accept. A refusal also
covers an evidence module that cannot be imported.

One review at a time per branch: the round ledger and the gate file each have
one path per repository, so two sessions reviewing the same branch share them.
Each refusal and write is decided from the files as they are then; nothing locks
them against the other session.

What this does not prove: `--overall` and `--escalated` are the caller's
report of the review's result, and a model can still write the gate file
by a path the write guard does not recognize. The PR hook's ledger and roster
checks are the mechanical control.

Stdlib-only.
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path
from typing import NamedTuple

_HOOKS_DIR = Path(__file__).resolve().parents[3] / "hooks"
_SCRIPTS_DIR = Path(__file__).resolve().parent

_UNBLOCK_HINT = (
    "fix the outstanding findings and rerun /dev-team:code-review; "
    "its round 1 resets the round ledger"
)
_OTHER_CHANGESET_NOTICE = "round ledger ignored: it belongs to another changeset"


def _import_module(name: str, directory: Path):
    """Import `name` from `directory` without leaving it on `sys.path`."""
    saved_path = list(sys.path)
    try:
        sys.path.insert(0, str(directory))
        return __import__(name)
    finally:
        sys.path[:] = saved_path


def _import_hooks_lib_module(name: str):
    return _import_module(name, _HOOKS_DIR / "lib")


def _gate_path(cwd: str) -> Path:
    """The gate file the PR hook reads, resolved without the evidence module,
    so a refusal can remove it even when that module cannot load."""
    artifact_paths = _import_hooks_lib_module("artifact_paths")
    return artifact_paths.resolve_file(
        "memory", artifact_paths.PR_REVIEW_GATE_FILE_NAME, cwd
    )


def _refuse(reason: str, gate_file: Path | None) -> int:
    if gate_file is not None:
        with contextlib.suppress(OSError):
            gate_file.unlink()
    print(f"REFUSED: .pr-review-passed not written — {reason}", file=sys.stderr)
    return 1


class RoundLedgerVerdict(NamedTuple):
    """What the round ledger says about this review: the `refusal` reason, or
    `None` when it does not refuse; and a `notice` for stderr, or `None`."""

    refusal: str | None = None
    notice: str | None = None


def _round_ledger_verdict(cwd: str, files: list[str]) -> RoundLedgerVerdict:
    """What this review's round ledger says. A ledger that is no evidence (see
    `finding_signature`) never refuses; one for another changeset adds a
    notice. An error reading it refuses: the escalation question stays open."""
    try:
        run_id = _import_hooks_lib_module("review_run_id").review_run_id(files)
        finding_signature = _import_module("finding_signature", _SCRIPTS_DIR)
        artifact_paths = _import_hooks_lib_module("artifact_paths")
        outcome = finding_signature.last_round_outcome(
            artifact_paths.resolve_file(
                "memory", artifact_paths.ROUND_LEDGER_FILE_NAME, cwd
            ),
            run_id,
        )
        notice = _OTHER_CHANGESET_NOTICE if outcome.other_changeset else None
        cause = outcome.escalation_cause()
    except Exception as error:  # noqa: BLE001 - fail closed: refuse, never write
        return RoundLedgerVerdict(refusal=f"could not read the round ledger: {error}")
    if cause is None:
        return RoundLedgerVerdict(notice=notice)
    return RoundLedgerVerdict(refusal=f"{cause}; {_UNBLOCK_HINT}", notice=notice)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--overall", required=True, choices=["pass", "warn", "fail"])
    parser.add_argument(
        "--escalated",
        action="store_true",
        help=(
            "the fix loop exited by escalation; required when the same issues "
            "persist, because the round ledger records only the round cap and an "
            "unfinished loop"
        ),
    )
    args = parser.parse_args(argv)

    cwd = str(Path.cwd())
    try:
        gate_file = _gate_path(cwd)
    except Exception as error:  # noqa: BLE001 - refuse; nothing to remove
        return _refuse(f"could not resolve the gate file path: {error}", None)

    if args.overall == "fail":
        return _refuse("the review's overall result is fail", gate_file)
    if args.escalated:
        return _refuse(
            "the review's fix loop escalated with issues outstanding", gate_file
        )

    try:
        evidence = _import_hooks_lib_module("pr_review_evidence")
    except Exception as error:  # noqa: BLE001 - fail closed: refuse, never write
        return _refuse(f"could not load the evidence check: {error}", gate_file)
    try:
        state = evidence.read_gate_inputs(cwd)
    except Exception:  # noqa: BLE001 - fail closed: refuse, never write
        state = None
    if state is None:
        return _refuse("could not compute the branch diff", gate_file)

    verdict = evidence.evidence_verdict(state.current_hash, cwd, state.diff)
    if verdict is not evidence.DOC_ONLY_EXEMPT:
        round_ledger = _round_ledger_verdict(cwd, state.diff.files)
        if round_ledger.notice:
            print(round_ledger.notice, file=sys.stderr)
        if round_ledger.refusal is not None:
            return _refuse(round_ledger.refusal, gate_file)

    if not verdict.passed:
        return _refuse(f"{verdict.matched_rule}\n{verdict.message}", gate_file)

    _import_hooks_lib_module("atomic_state").atomic_write(
        gate_file, state.current_hash + "\n", fail_open=False
    )
    print(f"wrote {gate_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
