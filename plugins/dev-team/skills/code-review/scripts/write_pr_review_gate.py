#!/usr/bin/env python3
"""Write `.claude/memory/.pr-review-passed`, or refuse to, from evidence.

`/code-review` step 9 calls this instead of writing the gate file by hand,
so the model that ran the review does not certify it. Who decides each
condition:

- **Review outcome** (`--overall`, `--escalated`): from the review's own
  aggregated result. `fail`, or any fix-loop escalation, refuses.
- **Branch-diff hash**: computed here, the same way the PR hook does.
- **Dispatch failures, recency, lens-roster coverage, doc-only exemption**:
  read from the dispatch ledger by the PR hook's own `_evidence_verdict`,
  loaded by path. The roster is recomputed from the diff, never taken from
  the orchestrator.

Exit 0: the gate file holds the branch-diff hash. Exit 1: refused, with the
reason on stderr; any gate file from an earlier review is removed, so a
refused review never leaves a gate the PR hook could accept.

Stdlib-only.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import sys
from pathlib import Path

_HOOK_PATH = Path(__file__).resolve().parents[3] / "hooks" / "pre_pr_review.py"


def _load_pr_hook():
    """The PR hook module, executed from its file; `sys.path` restored."""
    spec = importlib.util.spec_from_file_location(
        "pre_pr_review_for_writer", _HOOK_PATH
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {_HOOK_PATH}")
    module = importlib.util.module_from_spec(spec)
    saved_path = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved_path
    return module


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
    hook = _load_pr_hook()
    prepared = hook._prepare_gate(cwd)
    if prepared is None:
        return _refuse("could not compute the branch diff or the gate path", None)
    current_hash, files, added, gate_file = prepared

    if args.overall == "fail":
        return _refuse("the review's overall result is fail", gate_file)
    if args.escalated:
        return _refuse(
            "the review's fix loop escalated with issues outstanding", gate_file
        )

    verdict = hook._evidence_verdict(current_hash, cwd, files, added)
    if not verdict.passed:
        return _refuse(f"{verdict.matched_rule}\n{verdict.message}", gate_file)

    gate_file.write_text(current_hash + "\n", encoding="utf-8")
    print(f"wrote {gate_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
