"""#225 — /issues-from-plan must create a spec parent + slice children with
DAG-derived dependency links, and handle a missing spec and partial failure.
Documentation gate.

Ported from tests/commands/issues_from_plan_doc_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import pytest

from _repo_root import REPO_ROOT
from tests.commands._doc_refs import missing_refs

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "issues-from-plan" / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_skill_exists() -> None:
    assert SKILL.is_file()


def test_derives_dependency_links_from_dag_not_file_order(text: str) -> None:
    assert not missing_refs(text, {"issue_deps.py"}, "scripts")
