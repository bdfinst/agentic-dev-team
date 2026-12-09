#!/usr/bin/env python3
"""Write `.claude/memory/.pr-review-passed`, or refuse to, from evidence.

`/code-review` step 9 calls this instead of writing the gate file by hand,
so the model that ran the review does not certify it. Who decides each
condition:

- **Review outcome** (`--overall`, `--escalated`): from the review's own
  aggregated result. `fail`, or any fix-loop escalation, refuses.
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
report of the review's result, and nothing stops a direct write to the gate
file. The PR hook's ledger and roster checks are the mechanical control.

Stdlib-only.
"""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

_HOOKS_DIR = Path(__file__).resolve().parents[3] / "hooks"


def _import_hooks_lib_module(name: str):
    """Import a `hooks/lib` module without leaving it on `sys.path`."""
    saved_path = list(sys.path)
    try:
        sys.path.insert(0, str(_HOOKS_DIR / "lib"))
        return __import__(name)
    finally:
        sys.path[:] = saved_path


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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--overall", required=True, choices=["pass", "warn", "fail"])
    parser.add_argument(
        "--escalated",
        action="store_true",
        help="the fix loop exited by escalation (round cap, iteration limit, not converging)",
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
