"""Shared scan helpers for the tier-dispatch content tests.

`test_code_review_tier_override.py` and `test_build_tier_override.py` both scan
skill markdown for `Tier dispatch:` markers and `model` parameters. The regexes,
the markdown unit splitter, and the checks every dispatch site gets live here so
the two scans cannot drift apart.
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


#: A reason ends at its first sentence end or table-cell boundary.
_REASON_END_RE = re.compile(r"\.(?:\s|$)|\|")
MIN_EXEMPT_REASON_WORDS = 3


def assert_pointer_site(
    skills_dir: Path, protocol_path: Path, relative_path: str, anchor: str
) -> None:
    """The unit holding `anchor` links the protocol file and is not marked exempt."""
    path = skills_dir / relative_path
    unit = unit_holding(path, anchor)
    assert pointer_target(unit, path) == protocol_path.resolve(), (
        f"{anchor!r}: no `Tier dispatch:` link to the protocol file"
    )
    assert not EXEMPT_RE.search(unit), f"{anchor!r}: pointer site is marked exempt"


def assert_exempt_site(skills_dir: Path, relative_path: str, anchor: str) -> None:
    """The unit holding `anchor` states an exemption reason and carries no pointer."""
    unit = unit_holding(skills_dir / relative_path, anchor)
    exempt = EXEMPT_RE.search(unit)
    assert exempt, f"{anchor!r}: no `Tier dispatch exempt:` marker"
    reason = _REASON_END_RE.split(exempt.group(1), maxsplit=1)[0]
    assert len(reason.split()) >= MIN_EXEMPT_REASON_WORDS, (
        f"{anchor!r}: exempt reason {reason!r} is under {MIN_EXEMPT_REASON_WORDS} words"
    )
    assert not POINTER_RE.search(unit), f"{anchor!r}: exempt site also has a pointer"


def assert_markers_are_enumerated(
    skills_dir: Path, sites: list[tuple], path: Path, label: str
) -> None:
    """`path` holds exactly as many `Tier dispatch` markers as `sites` lists for it."""
    listed = [site for site in sites if skills_dir / site[0] == path]
    markers = MARKER_RE.findall(path.read_text(encoding="utf-8"))
    assert len(markers) == len(listed), (
        f"{label}: {len(markers)} markers, {len(listed)} listed sites"
    )


def assert_no_foreign_model_value(path: Path) -> None:
    """Every `model` parameter in `path` holds the printed-tier placeholder."""
    assert foreign_model_values(path.read_text(encoding="utf-8")) == []
