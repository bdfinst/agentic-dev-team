"""Executable contract of /plan's post-approval GitHub issue gate: the skill
names the shipped `git_origin_host.py` script and `issues-from-plan` skill, and
its consent prompt defaults to No.

Ported from tests/commands/plan_origin_gate_doc_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import pytest

from _repo_root import REPO_ROOT
from tests.commands._doc_refs import missing_refs

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "plan" / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    return SKILL.read_text(encoding="utf-8")


# contract-pin: command: /plan prompts [y/N] with default No before invoking /issues-from-plan
def test_default_is_no(text: str) -> None:
    bullet = next((x for x in text.splitlines() if x.startswith("- **`github`**")), "")
    assert "[y/N]" in bullet
    assert "default is **no**" in bullet.lower()
    assert "/issues-from-plan" in bullet


def test_plan_skill_names_the_shipped_git_origin_host_script() -> None:
    assert not missing_refs(SKILL, {"git_origin_host.py"}, "scripts")


def test_plan_skill_names_the_shipped_issues_from_plan_skill() -> None:
    assert not missing_refs(SKILL, {"issues-from-plan"}, "skills")
