"""Regression guard for #533: /test-health must pass its --path through
to /test-design explicitly and render the scope label in its Output
block, so a subtree audit never inherits a whole-repo score.

Ported from tests/docs/test_health_farley_scope_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

SKILLS = REPO_ROOT / "plugins" / "dev-team" / "skills"
SKILL = SKILLS / "test-health" / "SKILL.md"
TEST_DESIGN = SKILLS / "test-design" / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_documents_scoped_test_design_invocation_with_metavariable(
    text: str,
) -> None:
    # Every flag test-health passes to /test-design must be one /test-design
    # declares in its argument-hint, and the scope flag must be among them.
    hint = re.search(
        r"^argument-hint: (.*)$", TEST_DESIGN.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert hint is not None
    declared = set(re.findall(r"--[a-z-]+", hint.group(1)))
    passed = set(re.findall(r"/test-design (--[a-z-]+)", text))
    assert "--path" in passed
    assert passed <= declared
