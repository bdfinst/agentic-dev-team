"""Content test: /build dispatches at the tier `escalate_tier.py` prints.

Scans the /build skill files. Each Agent dispatch site is either a pointer to
`knowledge/tier-dispatch-protocol.md` or marked exempt with a reason, no
Agent-call `model` parameter holds a tier name, and the step report names the
escalation.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
SKILLS_DIR = PLUGIN_ROOT / "skills"
BUILD_DIR = SKILLS_DIR / "build"
BUILD_SKILL = BUILD_DIR / "SKILL.md"
PROTOCOL_PATH = PLUGIN_ROOT / "knowledge" / "tier-dispatch-protocol.md"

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

POINTER = "pointer"
EXEMPT = "exempt"

#: Every Agent dispatch on the /build path:
#: (file under skills/, text that identifies the site, how it is handled).
DISPATCH_SITES = [
    ("build/SKILL.md", "in **criteria verification mode**: pass it", EXEMPT),
    ("build/SKILL.md", "**Implementer tier dispatch.**", POINTER),
    ("build/SKILL.md", "- **complex**: **Dispatch-capability gate", POINTER),
    ("build/SKILL.md", "6. **Slice review checkpoint (batched).**", POINTER),
    ("build/SKILL.md", "**Verification-mode re-dispatch (#1628)", EXEMPT),
    ("build/SKILL.md", "Dispatch `acceptance-examiner` by `subagent_type`", EXEMPT),
]
POINTER_SITES = [site for site in DISPATCH_SITES if site[2] == POINTER]
EXEMPT_SITES = [site for site in DISPATCH_SITES if site[2] == EXEMPT]
MIN_EXEMPT_REASON_WORDS = 3
REPORT_ANCHOR = "**Step report escalation line.**"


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
    assert len(holders) == 1, f"{path.name}: {anchor!r} matches {len(holders)} units"
    return holders[0]


def pointer_target(unit: str, path: Path) -> Path | None:
    match = POINTER_RE.search(unit)
    if not match:
        return None
    return (path.parent / match.group(1)).resolve()


def scan_id(path: Path) -> str:
    return path.relative_to(PLUGIN_ROOT).as_posix()


def model_scan_files() -> list[Path]:
    return sorted([*BUILD_DIR.rglob("*.md"), PROTOCOL_PATH])


def marker_scan_paths() -> list[Path]:
    """The model-scan files plus every file that lists a dispatch site."""
    listed = {SKILLS_DIR / relative_path for relative_path, _, _ in DISPATCH_SITES}
    return sorted({*model_scan_files(), *listed})


def foreign_model_values(text: str) -> list[str]:
    """Every `model` parameter value that is not the printed-tier placeholder."""
    return [value for value in MODEL_PARAM_RE.findall(text) if value != PLACEHOLDER]


# contract-pin: path: a pointer site links the shared protocol file and is not exempt
@pytest.mark.parametrize(("relative_path", "anchor", "kind"), POINTER_SITES)
def test_pointer_site_links_the_protocol_and_is_not_exempt(relative_path, anchor, kind):
    path = SKILLS_DIR / relative_path
    unit = unit_holding(path, anchor)
    assert pointer_target(unit, path) == PROTOCOL_PATH.resolve()
    assert not EXEMPT_RE.search(unit)


# contract-pin: path: an exempt site states a reason and carries no pointer
@pytest.mark.parametrize(("relative_path", "anchor", "kind"), EXEMPT_SITES)
def test_exempt_site_states_a_reason_and_has_no_pointer(relative_path, anchor, kind):
    unit = unit_holding(SKILLS_DIR / relative_path, anchor)
    exempt = EXEMPT_RE.search(unit)
    assert exempt
    reason = re.split(r"\.(?:\s|$)", exempt.group(1), maxsplit=1)[0]
    assert len(reason.split()) >= MIN_EXEMPT_REASON_WORDS
    assert not POINTER_RE.search(unit)


# contract-pin: path: a Tier dispatch marker in a file with no listed site is unlisted
@pytest.mark.parametrize("path", marker_scan_paths(), ids=scan_id)
def test_every_tier_dispatch_marker_is_an_enumerated_site(path):
    listed = [site for site in DISPATCH_SITES if SKILLS_DIR / site[0] == path]
    markers = MARKER_RE.findall(path.read_text(encoding="utf-8"))
    assert len(markers) == len(listed)


# contract-pin: path: no tier name sits in an Agent-call model parameter
@pytest.mark.parametrize("path", model_scan_files(), ids=scan_id)
def test_no_model_parameter_holds_a_non_placeholder_value(path):
    """Every `model` parameter in the scanned docs holds the printed-tier placeholder."""
    assert foreign_model_values(path.read_text(encoding="utf-8")) == []


# contract-pin: path: the implementer dispatch passes the printed tier placeholder
def test_implementer_dispatch_passes_the_printed_tier_placeholder():
    unit = unit_holding(BUILD_SKILL, "**Implementer tier dispatch.**")
    assert PLACEHOLDER in MODEL_PARAM_RE.findall(unit)


@pytest.mark.parametrize(
    ("literal_call", "expected"),
    [
        ("model: sonnet", "sonnet"),
        ("model: `opus`", "opus"),
        ('model="haiku"', "haiku"),
        ('"model": "opus"', "opus"),
    ],
)
def test_skill_copy_with_a_literal_model_fails_the_scan(literal_call, expected):
    text = BUILD_SKILL.read_text(encoding="utf-8")
    assert f"model: {PLACEHOLDER}" in text
    copy = text.replace(f"model: {PLACEHOLDER}", literal_call, 1)
    assert foreign_model_values(copy) == [expected]


# contract-pin: schema-field: the step report line names signals, start tier, and dispatch tier
def test_step_report_line_names_signals_start_tier_and_dispatch_tier():
    unit = " ".join(unit_holding(BUILD_SKILL, REPORT_ANCHOR).split())
    assert "`Escalation: <signals>; start <start>; dispatch <dispatch>`" in unit


# contract-pin: schema-field: the step report notes tier-decision-unavailable and the input size
@pytest.mark.parametrize(
    "note",
    [
        "For `decide` exit 2 the line is `Escalation: tier-decision-unavailable`.",
        (
            "For exit 3 the step is not dispatched, and the line is "
            "`Escalation: stopped; input size <N>`."
        ),
    ],
)
def test_step_report_line_covers_the_decide_error_exits(note):
    unit = " ".join(unit_holding(BUILD_SKILL, REPORT_ANCHOR).split())
    assert note in unit


# contract-pin: anchor: the report line sends the exit-code actions to the protocol section
def test_step_report_line_points_to_the_protocol_exit_codes():
    unit = unit_holding(BUILD_SKILL, REPORT_ANCHOR)
    assert 'The protocol\'s "Exit codes of `decide`"' in unit
    assert "## Exit codes of `decide`" in PROTOCOL_PATH.read_text(encoding="utf-8")
