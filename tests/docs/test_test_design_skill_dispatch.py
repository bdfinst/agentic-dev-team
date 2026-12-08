"""Skills dispatched by /test-design must be invoked via the Skill tool,
not Agent. Regression guard for: "Agent type 'dev-team:test-design-advisor'
not found"

Ported from tests/docs/test_design_skill_dispatch_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

PLUGIN = REPO_ROOT / "plugins" / "dev-team"
SKILL = PLUGIN / "skills" / "test-design" / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_test_design_advisor_dispatched_with_skill_tool_not_agent(
    text: str,
) -> None:
    called = set(re.findall(r"Skill\(([\w-]+)", text))
    assert (PLUGIN / "skills" / "test-design-advisor" / "SKILL.md").is_file()
    assert not (PLUGIN / "agents" / "test-design-advisor.md").exists()
    assert called & {"test-design-advisor"}


def test_farley_score_dispatched_with_skill_tool_not_agent(text: str) -> None:
    called = set(re.findall(r"Skill\(([\w-]+)", text))
    assert (PLUGIN / "skills" / "farley-score" / "SKILL.md").is_file()
    assert not (PLUGIN / "agents" / "farley-score.md").exists()
    assert called & {"farley-score"}
