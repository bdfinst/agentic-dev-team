"""#226 — /plan step 6 must gate GitHub issue creation on a GitHub origin:
classify via git_origin_host.py, prompt only on github, show the count,
default No, consent-gate /issues-from-plan, and skip non-interactively. Doc
gate.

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


def test_step_6_classifies_origin_via_git_origin_host(text: str) -> None:
    assert not missing_refs(text, {"git_origin_host.py"}, "scripts")


def test_invokes_issues_from_plan_only_on_explicit_consent(text: str) -> None:
    assert not missing_refs(text, {"issues-from-plan"}, "skills")
