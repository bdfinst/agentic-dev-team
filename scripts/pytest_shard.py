#!/usr/bin/env python3
"""pytest_shard.py — print the pytest targets of one shard of the CI suite.

The suite's wall-clock is one pytest run. CI splits it across parallel jobs;
each job asks this script which test files it owns.

Assignment is deterministic: files are sorted by weight (heaviest first, path
as tie-break) and each goes to the shard with the least weight so far. A file's
weight is its measured seconds from `scripts/pytest-durations.json` (written by
`scripts/pytest_durations.py` from a junit report). A file the durations file
does not list, such as a new test, weighs its size times the suite's average
seconds per byte, so it is never free. Without a durations file every file
weighs its size. Every file lands in exactly one shard.

Usage:
    pytest_shard.py --shard 2/4 DIR_OR_FILE... [--ignore PATH]...
Prints one path per line. Exits 2 on a bad shard spec or an empty shard.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TEST_GLOB = "test_*.py"
REPO_ROOT = Path(__file__).resolve().parent.parent
DURATIONS_FILE = REPO_ROOT / "scripts" / "pytest-durations.json"


def load_durations(path: Path) -> dict[str, float]:
    """Measured seconds per test file, keyed by repo-relative posix path.

    A missing file means no measurements. A file that exists but is not a
    JSON object of numbers is an error: ignoring it would shard by size and
    hide the breakage.
    """
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(
        isinstance(v, (int, float)) and v >= 0 for v in data.values()
    ):
        raise ValueError(f"{path} must map test file paths to seconds")
    return {str(k): float(v) for k, v in data.items()}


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


def weights(files: list[Path], durations: dict[str, float]) -> dict[Path, float]:
    """Seconds each file is expected to take: measured, else size-scaled.

    Without any measurement a file weighs its size in bytes. With some, the
    unmeasured ones weigh size times the average seconds per byte of the
    measured ones, so both kinds share one unit.
    """
    sizes = {f: f.stat().st_size for f in files}
    measured = {f: durations[f.as_posix()] for f in files if f.as_posix() in durations}
    measured_bytes = sum(sizes[f] for f in measured)
    if not measured or not measured_bytes:
        return {f: float(sizes[f]) for f in files}
    seconds_per_byte = sum(measured.values()) / measured_bytes
    return {f: measured.get(f, sizes[f] * seconds_per_byte) for f in files}


def assign(
    files: list[Path], total: int, durations: dict[str, float] | None = None
) -> list[list[Path]]:
    weight = weights(files, durations or {})
    shards: list[list[Path]] = [[] for _ in range(total)]
    loads = [0.0] * total
    for file in sorted(files, key=lambda f: (-weight[f], str(f))):
        lightest = min(range(total), key=lambda i: (loads[i], i))
        shards[lightest].append(file)
        loads[lightest] += weight[file]
    return [sorted(s) for s in shards]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shard", required=True, help="i/N, 1-based")
    parser.add_argument("--ignore", action="append", default=[])
    parser.add_argument(
        "--durations",
        type=Path,
        default=DURATIONS_FILE,
        help="JSON of seconds per test file (default: %(default)s)",
    )
    parser.add_argument("targets", nargs="+")
    args = parser.parse_args(argv)
    try:
        index, total = parse_shard(args.shard)
    except ValueError as err:
        print(f"pytest_shard: {err}", file=sys.stderr)
        return 2
    try:
        durations = load_durations(args.durations)
    except (ValueError, OSError) as err:
        print(f"pytest_shard: {err}", file=sys.stderr)
        return 2
    mine = assign(collect(args.targets, args.ignore), total, durations)[index - 1]
    if not mine:
        print(f"pytest_shard: shard {args.shard} holds no test files", file=sys.stderr)
        return 2
    print("\n".join(str(f) for f in mine))
    return 0


if __name__ == "__main__":
    sys.exit(main())
