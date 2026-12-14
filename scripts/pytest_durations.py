#!/usr/bin/env python3
"""pytest_durations.py — turn a pytest junit report into per-file seconds.

`scripts/pytest_shard.py` balances the CI shards by these seconds. Regenerate
the file after the suite's timing changes:

    python3 -m pytest <dirs> -n auto --junitxml=junit.xml
    python3 scripts/pytest_durations.py junit.xml

Writes `scripts/pytest-durations.json`, a JSON object of repo-relative test
file path to total seconds across its tests, rounded to 0.1s, sorted by path.
A junit `classname` is a dotted module path plus an optional class, so each is
resolved to the longest dotted prefix that names a `.py` file under the repo.
A classname that names no file is reported and skipped.

Usage:
    pytest_durations.py JUNIT_XML [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "scripts" / "pytest-durations.json"


def resolve_file(classname: str, root: Path) -> str | None:
    """The repo-relative path of the module `classname` lives in, if any."""
    parts = classname.split(".")
    for end in range(len(parts), 0, -1):
        candidate = Path(*parts[:end]).with_suffix(".py")
        if (root / candidate).is_file():
            return candidate.as_posix()
    return None


def durations(junit: Path, root: Path) -> tuple[dict[str, float], list[str]]:
    """(seconds per file, classnames that name no file)."""
    totals: dict[str, float] = {}
    unresolved: set[str] = set()
    for case in ET.parse(junit).getroot().iter("testcase"):
        classname = case.get("classname", "")
        path = resolve_file(classname, root)
        if path is None:
            unresolved.add(classname)
            continue
        totals[path] = totals.get(path, 0.0) + float(case.get("time", 0))
    return totals, sorted(unresolved)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("junit", type=Path)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    try:
        totals, unresolved = durations(args.junit, REPO_ROOT)
    except (OSError, ET.ParseError) as err:
        print(f"pytest_durations: {err}", file=sys.stderr)
        return 2
    if not totals:
        print("pytest_durations: the report holds no test cases", file=sys.stderr)
        return 2
    for name in unresolved:
        print(f"pytest_durations: no file for classname {name!r}", file=sys.stderr)
    rounded = {path: round(totals[path], 1) for path in sorted(totals)}
    args.out.write_text(json.dumps(rounded, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(rounded)} files, {sum(rounded.values()):.0f}s total")
    return 0


if __name__ == "__main__":
    sys.exit(main())
