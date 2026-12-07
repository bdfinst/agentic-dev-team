"""Content contract for knowledge/test-review-division-of-labor.md.

Pins the section anchors that the test-review and test-smell-review agents
link to. Owner-assignment correctness (which agent owns which signal or
column) is a semantic property verified by plan-review reading, not by grep.

Ported from tests/knowledge/test_review_division_of_labor_tests.bats
(issue #675: bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

DOC = (
    REPO_ROOT
    / "plugins"
    / "dev-team"
    / "knowledge"
    / "test-review-division-of-labor.md"
)


SKILLS = REPO_ROOT / "plugins" / "dev-team" / "skills"


@pytest.fixture(scope="module")
def text() -> str:
    return DOC.read_text(encoding="utf-8")


def test_test_review_division_of_labor_md_exists() -> None:
    assert DOC.is_file()


# --- Anchors the review agents link to ---


# contract-pin: anchor: #the-two-roles, linked from test-smell-review.md
def test_pre_existing_the_two_roles_section_survives(text: str) -> None:
    assert "## The two roles" in text


# contract-pin: anchor: #the-rule-in-one-line, linked from test-review.md and test-smell-review.md
def test_pre_existing_the_rule_in_one_line_section_survives(text: str) -> None:
    assert "## The rule in one line" in text


def test_remedy_division_section_states_under_test_design_rule(text: str) -> None:
    # Every slash command the doc names must be a real skill, and the
    # advisor rule is stated under /test-design.
    commands = set(re.findall(r"`/([a-z][a-z0-9-]*)`", text))
    missing = sorted(c for c in commands if not (SKILLS / c / "SKILL.md").is_file())
    assert not missing, f"doc names slash commands with no skill: {missing}"
    assert "test-design" in commands
