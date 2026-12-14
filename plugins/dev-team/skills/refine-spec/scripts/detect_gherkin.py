#!/usr/bin/env python3
"""List the /refine-spec sources that hold Gherkin; the skill reads the ids.

Usage: detect_gherkin.py --work-dir D

A source holds Gherkin when it is a file source whose label ends in
`.feature` (case-insensitive), or when a line starting
with `Scenario:`, `Scenario Outline:`, `Scenario Template:`, or `Example:` is
followed by a line starting with a step keyword (`Given`, `When`, `Then`,
`And`, `But`, or `*`). Blank lines and `#` comment lines between the two are
skipped. Fenced blocks count like any other text. Prints one source id per
line, in manifest order, and nothing when no source holds Gherkin. Exit 2 with
one line on a missing or malformed work-directory file.
"""

from __future__ import annotations

import argparse
import itertools
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_findings as vf
import workdir
from classify_spec_input import FEATURE_EXTENSION, KIND_FILE

EXIT_BAD_WORK_DIR = 2

_HEADING_RE = re.compile(
    r"[ \t]*(?:Scenario Outline|Scenario Template|Scenario|Example):"
)
_STEP_RE = re.compile(r"[ \t]*(?:(?:Given|When|Then|And|But|\*)(?:[ \t]|$))")
_COMMENT_RE = re.compile(r"[ \t]*#")


def _next_content_line(lines: list[str], start: int) -> str | None:
    """Return the first line from `start` that is neither blank nor a comment."""
    for line in itertools.islice(lines, start, None):
        if line.strip() and _COMMENT_RE.match(line) is None:
            return line
    return None


def has_scenario_with_step(text: str) -> bool:
    """Return whether a scenario heading in `text` is followed by a step."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if _HEADING_RE.match(line) is None:
            continue
        following = _next_content_line(lines, index + 1)
        if following is not None and _STEP_RE.match(following) is not None:
            return True
    return False


def detect(work_dir: Path | str) -> list[str]:
    """Return the ids of the sources in `work_dir` that hold Gherkin."""
    manifest, texts = vf.load_source_texts(work_dir)
    return [
        source["id"]
        for source in manifest["sources"]
        if (
            source["kind"] == KIND_FILE
            and source["label"].lower().endswith(FEATURE_EXTENSION)
        )
        or has_scenario_with_step(texts[source["id"]])
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        ids = detect(args.work_dir)
    except workdir.WorkDirError as exc:
        print(exc, file=sys.stderr)
        return EXIT_BAD_WORK_DIR
    for source_id in ids:
        print(source_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
