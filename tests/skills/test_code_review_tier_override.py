"""Content test: /code-review dispatches at the tier `escalate_tier.py` prints.

Scans the /code-review path files. Each Agent dispatch site is either a pointer
to `knowledge/tier-dispatch-protocol.md` or marked exempt with a reason, and no
Agent-call `model` parameter holds a tier name.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
SKILLS_DIR = PLUGIN_ROOT / "skills"
CODE_REVIEW_DIR = SKILLS_DIR / "code-review"
PROTOCOL_PATH = PLUGIN_ROOT / "knowledge" / "tier-dispatch-protocol.md"

POINTER_RE = re.compile(r"Tier dispatch:\s+\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")
EXEMPT_RE = re.compile(r"Tier dispatch exempt: (\S[^\n]*)")
MARKER_RE = re.compile(r"Tier dispatch(?: exempt)?:")
UNIT_START_RE = re.compile(r"^\s*(?:[-*]|\d+\.|\|)\s")
#: The value written after `model:`, `model=` or `"model":` in a call example.
MODEL_PARAM_RE = re.compile(
    r"""\bmodel["'`]?\s*[:=]\s*["'`]?(<[^>]+>|[A-Za-z][\w.-]*)"""
)
#: What an Agent call's `model` holds: the tier `escalate_tier.py decide` printed.
PLACEHOLDER = "<dispatch tier>"

POINTER = "pointer"
EXEMPT = "exempt"

#: Every Agent dispatch reachable from /code-review:
#: (file under skills/, text that identifies the site, how it is handled).
DISPATCH_SITES = [
    ("code-review/SKILL.md", "| `--agent <name>` |", EXEMPT),
    ("code-review/SKILL.md", "- **Model**: Tier dispatch:", POINTER),
    ("code-review/SKILL.md", "Retry each failed agent **exactly once**", POINTER),
    ("code-review/SKILL.md", "Re-run only the agents whose remaining", EXEMPT),
    ("code-review/SKILL.md", "Dispatch exactly the `agents` it returns", POINTER),
    ("code-review/references/gap-sweep.md", "**Dispatch.** Dispatch", POINTER),
    ("code-review/references/gap-sweep.md", "dispatch the same prompt once", POINTER),
    ("code-review/references/refute-pass.md", "one `finding-verifier` per id", POINTER),
    ("code-review/references/refute-pass.md", "dispatch that verifier again", POINTER),
    ("code-review/references/refute-pass.md", "**Second check.**", POINTER),
    ("code-review/sliced-mode.md", "**Wave-bound the panel dispatch", POINTER),
    ("code-review/sliced-mode.md", "**Retry once per agent**", POINTER),
    ("speculative-build/SKILL.md", "Dispatch each candidate as the", EXEMPT),
]
#: Skills outside /code-review and /build keep the frontmatter rule, in these words.
FRONTMATTER_RULE_SKILLS = [
    ("review-agent", "frontmatter as declared"),
    ("claude-setup-review", "frontmatter as declared"),
    ("frontend-architecture", "frontmatter as declared"),
    ("test-design", "frontmatter as declared"),
    ("plan", "no dispatch-time override to pass"),
    ("speculative-build", "Pass no `model:` or `effort:` override."),
]
PATH_FILES = sorted({relative_path for relative_path, _, _ in DISPATCH_SITES})


def read_units(relative_path: str) -> list[str]:
    """Split a markdown file into paragraphs, list items, and table rows.

    A unit ends at a blank line or where the next list item or table row
    starts, so a marker on one bullet never counts for a neighbouring bullet.
    """
    units: list[list[str]] = [[]]
    text = (SKILLS_DIR / relative_path).read_text(encoding="utf-8")
    for line in text.splitlines():
        if not line.strip():
            units.append([])
        elif UNIT_START_RE.match(line) and units[-1]:
            units.append([line])
        else:
            units[-1].append(line)
    return ["\n".join(unit) for unit in units if unit]


def unit_holding(relative_path: str, anchor: str) -> str:
    holders = [unit for unit in read_units(relative_path) if anchor in unit]
    assert len(holders) == 1, (
        f"{relative_path}: {anchor!r} matches {len(holders)} units"
    )
    return holders[0]


def pointer_target(unit: str, relative_path: str) -> Path | None:
    match = POINTER_RE.search(unit)
    if not match:
        return None
    return ((SKILLS_DIR / relative_path).parent / match.group(1)).resolve()


# contract-pin: path: every dispatch site points at the shared protocol file
@pytest.mark.parametrize(("relative_path", "anchor", "kind"), DISPATCH_SITES)
def test_dispatch_site_defers_to_protocol_or_is_exempt(relative_path, anchor, kind):
    unit = unit_holding(relative_path, anchor)
    if kind == POINTER:
        assert pointer_target(unit, relative_path) == PROTOCOL_PATH.resolve()
    else:
        assert EXEMPT_RE.search(unit)


# contract-pin: path: a Tier dispatch marker outside the enumerated sites is unlisted
@pytest.mark.parametrize("relative_path", PATH_FILES)
def test_every_tier_dispatch_marker_is_an_enumerated_site(relative_path):
    text = (SKILLS_DIR / relative_path).read_text(encoding="utf-8")
    listed = [site for site in DISPATCH_SITES if site[0] == relative_path]
    assert len(MARKER_RE.findall(text)) == len(listed)


def model_scan_files() -> list[Path]:
    review_docs = [
        path
        for path in CODE_REVIEW_DIR.rglob("*.md")
        if "examples" not in path.relative_to(CODE_REVIEW_DIR).parts
    ]
    return sorted(
        [*review_docs, SKILLS_DIR / "speculative-build" / "SKILL.md", PROTOCOL_PATH]
    )


def foreign_model_values(text: str) -> list[str]:
    """Every `model` parameter value that is not the printed-tier placeholder."""
    return [value for value in MODEL_PARAM_RE.findall(text) if value != PLACEHOLDER]


# contract-pin: path: no tier name sits in an Agent-call model parameter
@pytest.mark.parametrize("path", model_scan_files(), ids=lambda path: path.name)
def test_no_model_parameter_holds_a_tier_name(path):
    assert foreign_model_values(path.read_text(encoding="utf-8")) == []


# contract-pin: path: the panel dispatch passes the printed tier placeholder
def test_panel_dispatch_passes_the_printed_tier_placeholder():
    text = (CODE_REVIEW_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert PLACEHOLDER in MODEL_PARAM_RE.findall(text)


@pytest.mark.parametrize(
    "literal_call",
    ["model: sonnet", "model: `opus`", 'model="haiku"', '"model": "opus"'],
)
def test_skill_copy_with_a_literal_model_fails_the_scan(literal_call):
    text = (CODE_REVIEW_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert f"model: {PLACEHOLDER}" in text
    copy = text.replace(f"model: {PLACEHOLDER}", literal_call, 1)
    assert foreign_model_values(copy) != []


# contract-pin: frontmatter: other skills still say not to override the frontmatter model
@pytest.mark.parametrize(("skill", "rule"), FRONTMATTER_RULE_SKILLS)
def test_other_skills_keep_the_frontmatter_rule(skill, rule):
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    assert rule in " ".join(text.split())
