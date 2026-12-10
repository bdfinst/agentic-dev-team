"""Senior SDET identity, routing, and behavior guards for qa-engineer.md.

Source: reports/improve-qa-agent.md

Ported from tests/agents/qa_engineer_sdet_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
QA = AGENTS / "qa-engineer.md"
SKILLS = REPO_ROOT / "plugins" / "dev-team" / "skills"
ORCH = AGENTS / "orchestrator.md"


@pytest.fixture(scope="module")
def qa_text() -> str:
    return QA.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def orch_text() -> str:
    return ORCH.read_text(encoding="utf-8")


def test_routing_table_references_four_primary_test_skills(qa_text: str) -> None:
    for skill in (
        "test-health",
        "cd-test-architecture",
        "test-design-advisor",
        "/test-design",
    ):
        assert skill in qa_text, f"missing: {skill}"


def test_orchestrator_routes_strategic_test_design_via_qa_engineer_to_test_health(
    orch_text: str,
) -> None:
    heading = "### Test-review request routing"
    assert heading in orch_text, f"orchestrator.md lost the heading {heading!r}"
    section = orch_text.split(heading, 1)[1].split("\n## ", 1)[0]
    routed = set(re.findall(r"`/?([a-z][a-z-]+)`", section))
    assert {"qa-engineer", "test-health"} <= routed
    unresolved = sorted(
        name
        for name in routed
        if not (AGENTS / f"{name}.md").is_file()
        and not (SKILLS / name / "SKILL.md").is_file()
    )
    assert unresolved == []
