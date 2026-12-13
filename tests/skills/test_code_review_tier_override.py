"""Content test: /code-review dispatches at the tier `escalate_tier.py` prints.

Scans the /code-review path files. Each Agent dispatch site is either a pointer
to `knowledge/tier-dispatch-protocol.md` or marked exempt with a reason, and no
Agent-call `model` parameter holds a tier name.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _tier_dispatch_scan import (
    EXEMPT_RE,
    MARKER_RE,
    MODEL_PARAM_RE,
    PLACEHOLDER,
    POINTER_RE,
    foreign_model_values,
    normalized_unit,
    pointer_target,
    unit_holding,
)

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
SKILLS_DIR = PLUGIN_ROOT / "skills"
CODE_REVIEW_DIR = SKILLS_DIR / "code-review"
PROTOCOL_PATH = PLUGIN_ROOT / "knowledge" / "tier-dispatch-protocol.md"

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
POINTER_SITES = [site for site in DISPATCH_SITES if site[2] == POINTER]
EXEMPT_SITES = [site for site in DISPATCH_SITES if site[2] == EXEMPT]
MIN_EXEMPT_REASON_WORDS = 3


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
    reason_words = [word for word in exempt.group(1).split() if word != "|"]
    assert len(reason_words) >= MIN_EXEMPT_REASON_WORDS
    assert not POINTER_RE.search(unit)


def model_scan_files() -> list[Path]:
    review_docs = [
        path
        for path in CODE_REVIEW_DIR.rglob("*.md")
        if "examples" not in path.relative_to(CODE_REVIEW_DIR).parts
    ]
    return sorted(
        [*review_docs, SKILLS_DIR / "speculative-build" / "SKILL.md", PROTOCOL_PATH]
    )


def scan_id(path: Path) -> str:
    return path.relative_to(PLUGIN_ROOT).as_posix()


def marker_scan_paths() -> list[Path]:
    """The model-scan files plus every file that lists a dispatch site."""
    listed = {SKILLS_DIR / relative_path for relative_path, _, _ in DISPATCH_SITES}
    return sorted({*model_scan_files(), *listed})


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


# contract-pin: path: the panel dispatch passes the printed tier placeholder
def test_panel_dispatch_passes_the_printed_tier_placeholder():
    unit = unit_holding(CODE_REVIEW_DIR / "SKILL.md", "- **Model**:")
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
    text = (CODE_REVIEW_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert f"model: {PLACEHOLDER}" in text
    copy = text.replace(f"model: {PLACEHOLDER}", literal_call, 1)
    assert foreign_model_values(copy) == [expected]


# contract-pin: command: the second check runs only when the first verifier's decide printed escalation on
def test_second_check_runs_only_when_escalation_is_on():
    protocol = normalized_unit(PROTOCOL_PATH, "- **Second check.**")
    assert (
        "Run it only when the `decide` that chose the first verifier's tier "
        "printed `escalation` `on`."
    ) in protocol
    refute_pass = normalized_unit(
        CODE_REVIEW_DIR / "references" / "refute-pass.md", "**Second check.**"
    )
    assert "Only when the first verifier's `decide` printed `escalation` `on`" in (
        refute_pass
    )


# contract-pin: frontmatter: other skills still say not to override the frontmatter model
@pytest.mark.parametrize(("skill", "rule"), FRONTMATTER_RULE_SKILLS)
def test_other_skills_keep_the_frontmatter_rule(skill, rule):
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    assert rule in " ".join(text.split())
