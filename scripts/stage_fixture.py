#!/usr/bin/env python3
"""Copy an eval fixture under an opaque name and print the staged path.

A fixture's stem often reveals its verdict (`clean`, `all-criteria-met`), and the
agent under test sees the path it is given. `/agent-eval` dispatches against the
staged path this prints, never the real one. The stem stays the key everywhere
else.

Usage: stage_fixture.py <fixture-path> <staging-dir>
"""

from __future__ import annotations

import sys
from pathlib import Path

_PACKAGE_PARENT = Path(__file__).resolve().parent / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from model_effort.fixtures import stage_copy


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    if not argv[1].strip():
        print("staging-dir must not be empty", file=sys.stderr)
        return 2
    fixture = Path(argv[0])
    if not fixture.exists():
        print(f"no such fixture: {fixture}", file=sys.stderr)
        return 2
    print(stage_copy(fixture, Path(argv[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
