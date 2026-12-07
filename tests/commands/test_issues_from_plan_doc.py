"""Executable contract of the /issues-from-plan skill doc: the skill exists
and names the shipped `issue_deps.py` script that derives dependency links.

Ported from tests/commands/issues_from_plan_doc_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

from _repo_root import REPO_ROOT
from tests.commands._doc_refs import missing_refs

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "issues-from-plan" / "SKILL.md"


def test_skill_exists() -> None:
    assert SKILL.is_file()


def test_skill_names_the_shipped_issue_deps_script() -> None:
    assert not missing_refs(SKILL, {"issue_deps.py"}, "scripts")
