#!/usr/bin/env python3
"""review_run_id — the one review run-id hash.

A run id names one review's changeset: the first 16 hex characters of sha256
over the file paths sorted by code point, each followed by a newline, with no
deduplication. That is what `printf '%s\\n' <files> | LC_ALL=C sort | sha256sum |
cut -c1-16` prints for UTF-8 paths; a shell `sort` under another locale orders
non-ASCII paths differently. `/code-review` step 6a passes the id to
`finding_signature.py`, and `write_pr_review_gate.py` recomputes it to find that
review's round ledger, so both must hash the same list.

Modes:

- `--branch-diff`: hash the branch diff's files, read the way the gate writer
  reads them (`pr_review_evidence.read_gate_inputs`). Exits 1 when the branch diff
  cannot be determined or is empty.
- default (list mode): hash the paths on stdin, one per line. Exits 1 when
  stdin holds no path.

Stdlib-only.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from stdin_guard import stream_can_reach_eof

RUN_ID_LENGTH = 16


def review_run_id(files) -> str:
    """The run id of the changeset touching `files`: order does not matter."""
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(f"{path}\n".encode())
    return digest.hexdigest()[:RUN_ID_LENGTH]


def _branch_diff_files(cwd: str) -> list[str] | None:
    import pr_review_evidence

    state = pr_review_evidence.read_gate_inputs(cwd)
    return None if state is None else list(state.diff.files)


def _stdin_files() -> list[str]:
    """The paths on stdin, one per non-blank line; none when stdin is empty or
    can never end."""
    if not stream_can_reach_eof(sys.stdin):
        return []
    return [line for line in sys.stdin.read().splitlines() if line.strip()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--branch-diff",
        action="store_true",
        help="hash the branch diff's files instead of reading paths from stdin",
    )
    args = parser.parse_args(argv)

    if args.branch_diff:
        files = _branch_diff_files(str(Path.cwd()))
        failure_message = "could not compute the branch diff"
    else:
        files = _stdin_files()
        failure_message = "no file paths on stdin (pipe them in, or pass --branch-diff)"
    if not files:
        print(f"review_run_id: {failure_message}", file=sys.stderr)
        return 1

    print(review_run_id(files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
