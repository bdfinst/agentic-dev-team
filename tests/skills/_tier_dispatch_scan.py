"""Shared scan helpers for the tier-dispatch content tests.

`test_code_review_tier_override.py` and `test_build_tier_override.py` both scan
skill markdown for `Tier dispatch:` markers and `model` parameters. The regexes
and the markdown unit splitter live here so the two scans cannot drift apart.
"""

from __future__ import annotations

import re
from pathlib import Path

POINTER_RE = re.compile(r"Tier dispatch:\s+\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")
EXEMPT_RE = re.compile(r"Tier dispatch exempt: (\S[^\n]*)")
MARKER_RE = re.compile(r"Tier dispatch(?: exempt)?:")
UNIT_START_RE = re.compile(r"^\s*(?:[-*]|\d+\.|\|)\s")
#: The value written after `model:`, `model=` or `"model":` in a call example.
MODEL_PARAM_RE = re.compile(
    r"""\bmodel["'`]?\s*[:=]\s*["'`]?(<[^>]+>|[A-Za-z][\w.-]*)""",
    re.IGNORECASE,
)
#: What an Agent call's `model` holds: the tier `escalate_tier.py decide` printed.
PLACEHOLDER = "<dispatch tier>"


def read_units(path: Path) -> list[str]:
    """Split a markdown file into paragraphs, list items, and table rows.

    A unit ends at a blank line or where the next list item or table row
    starts, so a marker on one bullet never counts for a neighbouring bullet.
    """
    units: list[list[str]] = [[]]
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            units.append([])
        elif UNIT_START_RE.match(line) and units[-1]:
            units.append([line])
        else:
            units[-1].append(line)
    return ["\n".join(unit) for unit in units if unit]


def unit_holding(path: Path, anchor: str) -> str:
    holders = [unit for unit in read_units(path) if anchor in unit]
    assert len(holders) == 1, (
        f"{path.parent.name}/{path.name}: {anchor!r} matches {len(holders)} units"
    )
    return holders[0]


def normalized_unit(path: Path, anchor: str) -> str:
    """The unit holding `anchor`, with every whitespace run collapsed to one space."""
    return " ".join(unit_holding(path, anchor).split())


def pointer_target(unit: str, path: Path) -> Path | None:
    match = POINTER_RE.search(unit)
    if not match:
        return None
    return (path.parent / match.group(1)).resolve()


def foreign_model_values(text: str) -> list[str]:
    """Every `model` parameter value that is not the printed-tier placeholder."""
    return [value for value in MODEL_PARAM_RE.findall(text) if value != PLACEHOLDER]
