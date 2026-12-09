#!/usr/bin/env python3
"""Write `.claude/memory/.pr-review-passed`, or refuse to, from evidence.

`/code-review` step 9 calls this instead of writing the gate file by hand,
so the model that ran the review does not certify it. Who decides each
condition:

- **Review outcome** (`--overall`, `--escalated`): `--overall` is the review's
  own aggregated result, and `fail` refuses. A fix-loop escalation comes from
  the round ledger (`.claude/memory/review-round-state.json`, kept by
  `finding_signature.py`): this branch's ledger whose last round did not
  converge refuses, without any flag. `--escalated` can only make the check
  stricter. A ledger that is absent, malformed, empty, 24 h old or older, or
  for another changeset is no evidence, and `--escalated` decides.
- **Branch-diff hash**: computed here, the same way the PR hook does.
- **Dispatch failures, recency, lens-roster coverage, doc-only exemption**:
  read from the dispatch ledger by `hooks/lib/pr_review_evidence.py`, the
  evidence check the PR hook applies too. The roster is recomputed from the
  diff, never taken from the orchestrator.

Exit 0: the gate file holds the branch-diff hash. Exit 1: refused, with the
reason on stderr; any gate file from an earlier review is removed, so a
refused review never leaves a gate the PR hook could accept. A refusal also
covers an evidence module that cannot be imported.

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

_HOOKS_DIR = Path(__file__).resolve().parents[3] / "hooks"
_SCRIPTS_DIR = Path(__file__).resolve().parent

_ROUND_LEDGER_FILE_NAME = "review-round-state.json"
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


def _escalation_cause(reason: str | None, finding_signature) -> str | None:
    """The refusal's cause phrase for a ledger whose last round ended with
    `reason`; `None` when it converged."""
    if reason == finding_signature.REASON_CONVERGED:
        return None
    if reason == finding_signature.REASON_ROUND_CAP:
        return "round cap reached"
    if reason is None:
        return "fix loop unfinished"
    return f"fix loop ended with {reason}"


def _ledger_refusal(cwd: str, files: list[str]) -> str | None:
    """Why this review's round ledger refuses the gate, or `None` when it
    does not. A ledger that is no evidence (see `finding_signature`) never
    refuses; one for another changeset prints a notice. An error reading it
    refuses: the escalation question stays open."""
    try:
        run_id = _import_hooks_lib_module("review_run_id").review_run_id(files)
        finding_signature = _import_module("finding_signature", _SCRIPTS_DIR)
        artifact_paths = _import_hooks_lib_module("artifact_paths")
        outcome = finding_signature.last_round_outcome(
            artifact_paths.resolve_file("memory", _ROUND_LEDGER_FILE_NAME, cwd),
            run_id,
        )
        if outcome.other_changeset:
            print(_OTHER_CHANGESET_NOTICE, file=sys.stderr)
        if not outcome.found:
            return None
        cause = _escalation_cause(outcome.reason, finding_signature)
    except Exception as error:  # noqa: BLE001 - fail closed: refuse, never write
        return f"could not read the round ledger: {error}"
    if cause is None:
        return None
    position = f" at round {outcome.round_number}" if outcome.round_number else ""
    return f"{cause}{position}; {_UNBLOCK_HINT}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--overall", required=True, choices=["pass", "warn", "fail"])
    parser.add_argument(
        "--escalated",
        action="store_true",
        help=(
            "the fix loop exited by escalation (round cap, iteration limit, not "
            "converging); the round ledger refuses an escalation without it"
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
        prepared = evidence.prepare_gate(cwd)
    except Exception:  # noqa: BLE001 - fail closed: refuse, never write
        prepared = None
    if prepared is None:
        return _refuse("could not compute the branch diff", gate_file)
    current_hash, diff, _ = prepared

    ledger_refusal = _ledger_refusal(cwd, diff.files)
    if ledger_refusal is not None:
        return _refuse(ledger_refusal, gate_file)

    verdict = evidence.evidence_verdict(current_hash, cwd, diff)
    if not verdict.passed:
        return _refuse(f"{verdict.matched_rule}\n{verdict.message}", gate_file)

    _import_hooks_lib_module("atomic_state").atomic_write(
        gate_file, current_hash + "\n", fail_open=False
    )
    print(f"wrote {gate_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
