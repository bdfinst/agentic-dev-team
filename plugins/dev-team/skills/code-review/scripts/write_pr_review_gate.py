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

What this does not prove: `--overall` and `--escalated` are the caller's
report of the review's result, and nothing stops a direct write to the gate
file. The PR hook's ledger and roster checks are the mechanical control.

Stdlib-only.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

_HOOKS_DIR = Path(__file__).resolve().parents[3] / "hooks"
_HOOK_PATH = _HOOKS_DIR / "pre_pr_review.py"
_GATE_FILE_NAME = ".pr-review-passed"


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


def _gate_path(cwd: str) -> Path:
    """The gate file the PR hook reads, resolved without the hook, so a
    refusal can remove it even when the hook cannot load."""
    saved_path = list(sys.path)
    try:
        sys.path.insert(0, str(_HOOKS_DIR / "lib"))
        from artifact_paths import resolve_file  # type: ignore[import-not-found]
    finally:
        sys.path[:] = saved_path
    return resolve_file("memory", _GATE_FILE_NAME, cwd)


def _write_atomically(gate_file: Path, text: str) -> None:
    """Replace `gate_file` in one step: a reader sees the old file or the
    new one, never a partial write."""
    gate_file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=gate_file.parent, prefix=gate_file.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, gate_file)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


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
        hook = _load_pr_hook()
        prepared = hook._prepare_gate(cwd)
    except Exception:  # noqa: BLE001 - fail closed: refuse, never write
        prepared = None
    if prepared is None:
        return _refuse("could not compute the branch diff", gate_file)
    current_hash, diff, _hook_gate_file = prepared

    verdict = hook._evidence_verdict(current_hash, cwd, diff)
    if not verdict.passed:
        return _refuse(f"{verdict.matched_rule}\n{verdict.message}", gate_file)

    _write_atomically(gate_file, current_hash + "\n")
    print(f"wrote {gate_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
