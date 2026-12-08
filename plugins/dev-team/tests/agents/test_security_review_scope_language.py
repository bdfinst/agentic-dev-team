"""Content checks for security-review.md's `## Non-Goals` section and its
confidence-gating instruction (issue #1772).

The confidence-gating instruction reuses this repo's existing
`high/medium/none` enum (`knowledge/review-agent-output-contract.md`) — a
low-certainty finding maps to `confidence: none`, never a new "low" tier. The
Trigger context section's repo paths must resolve to real files.
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

AGENT = REPO_ROOT / "plugins" / "dev-team" / "agents" / "security-review.md"

# `plugins/<plugin>/.../<file>.md|yaml`, without a trailing `:line-range`.
_REPO_PATH_REF = re.compile(r"plugins/[\w./-]+?\.(?:md|yaml)(?![\w/*])")


def _text() -> str:
    return AGENT.read_text(encoding="utf-8")


def test_non_goals_heading_has_at_least_three_bullets() -> None:
    text = _text()
    assert "## Non-Goals" in text, (
        "security-review.md is missing a '## Non-Goals' heading"
    )
    section = text.split("## Non-Goals", 1)[1].split("\n## ", 1)[0]
    bullets = [line for line in section.splitlines() if line.strip().startswith("- ")]
    assert len(bullets) >= 3, (
        f"'## Non-Goals' section has {len(bullets)} bullet(s); expected at least 3"
    )


def test_confidence_none_co_located_with_low_certainty_framing() -> None:
    text = _text()
    idx = text.find("confidence: none")
    assert idx != -1, "expected the literal instruction text 'confidence: none'"
    window = text[max(0, idx - 400) : idx + 400]
    assert "low-certainty" in window or "low certainty" in window, (
        "'confidence: none' should be co-located with low-certainty finding framing"
    )


def test_trigger_context_repo_paths_exist() -> None:
    """The Trigger context section names repo files (the security-assessment
    pipeline skill, the rule map). Each must exist, so the whole-repo
    invocation it describes points at real code."""
    text = _text()
    assert "## Trigger context" in text
    trigger_section = text.split("## Trigger context", 1)[1].split("\n## ", 1)[0]
    paths = _REPO_PATH_REF.findall(trigger_section)
    assert paths, "Trigger context names no plugins/... file path"
    for path in paths:
        assert (REPO_ROOT / path).is_file(), path
    (pipeline,) = [
        p for p in paths if p.endswith("security-assessment-pipeline/SKILL.md")
    ]
    assert "Phase 1b" in trigger_section
    assert re.search(
        r"^Phase 1b:", (REPO_ROOT / pipeline).read_text(encoding="utf-8"), re.MULTILINE
    ), "the pipeline SKILL.md no longer defines the Phase 1b the trigger context cites"


def test_non_goals_out_of_diff_bullet_remains_unqualified() -> None:
    """The Non-Goals bullet excluding pre-existing out-of-diff vulnerabilities
    must stay absolute — no carve-out qualifiers added to its own text."""
    text = _text()
    assert "## Non-Goals" in text
    section = text.split("## Non-Goals", 1)[1].split("\n## ", 1)[0]
    bullet_line = next(
        line for line in section.splitlines() if "out-of-diff scope creep" in line
    )
    assert bullet_line.strip() == (
        "- Flag pre-existing vulnerabilities outside the diff under review "
        "(out-of-diff scope creep)"
    ), (
        "the out-of-diff Non-Goals bullet must remain absolute/unqualified "
        f"in its own text; got: {bullet_line!r}"
    )
