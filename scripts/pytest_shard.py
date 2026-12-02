#!/usr/bin/env python3
"""pytest_shard.py — print the pytest targets of one shard of the CI suite.

The suite's wall-clock is one pytest run. CI splits it across parallel jobs;
each job asks this script which test files it owns.

Assignment is deterministic and needs no state: files are sorted by size
(largest first, path as tie-break) and each goes to the shard with the least
bytes so far. Size is a proxy for run time, so shards stay close without a
durations file that goes stale. Every file lands in exactly one shard.

Usage:
    pytest_shard.py --shard 2/4 DIR_OR_FILE... [--ignore PATH]...
Prints one path per line. Exits 2 on a bad shard spec or an empty shard.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

TEST_GLOB = "test_*.py"


def parse_shard(spec: str) -> tuple[int, int]:
    """Return (index, total) for "i/N", 1-based; raise ValueError otherwise."""
    try:
        index_text, total_text = spec.split("/")
        index, total = int(index_text), int(total_text)
    except ValueError:
        raise ValueError(f"shard must look like 2/4, got {spec!r}") from None
    if total < 1 or not 1 <= index <= total:
        raise ValueError(f"shard {spec!r} is out of range")
    return index, total


def collect(targets: list[str], ignores: list[str]) -> list[Path]:
    ignored = {Path(p) for p in ignores}
    found: set[Path] = set()
    for target in targets:
        path = Path(target)
        files = [path] if path.is_file() else sorted(path.rglob(TEST_GLOB))
        found.update(f for f in files if f not in ignored)
    return sorted(found)


def assign(files: list[Path], total: int) -> list[list[Path]]:
    shards: list[list[Path]] = [[] for _ in range(total)]
    loads = [0] * total
    for file in sorted(files, key=lambda f: (-f.stat().st_size, str(f))):
        lightest = min(range(total), key=lambda i: (loads[i], i))
        shards[lightest].append(file)
        loads[lightest] += file.stat().st_size
    return [sorted(s) for s in shards]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shard", required=True, help="i/N, 1-based")
    parser.add_argument("--ignore", action="append", default=[])
    parser.add_argument("targets", nargs="+")
    args = parser.parse_args(argv)
    try:
        index, total = parse_shard(args.shard)
    except ValueError as err:
        print(f"pytest_shard: {err}", file=sys.stderr)
        return 2
    mine = assign(collect(args.targets, args.ignore), total)[index - 1]
    if not mine:
        print(f"pytest_shard: shard {args.shard} holds no test files", file=sys.stderr)
        return 2
    print("\n".join(str(f) for f in mine))
    return 0


if __name__ == "__main__":
    sys.exit(main())
