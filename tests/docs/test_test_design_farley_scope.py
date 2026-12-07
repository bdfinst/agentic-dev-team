"""Regression guard for #533: Farley Score in /test-design must honor
--path / --since scope and label the score with the scope it was
computed over.

Ported from tests/docs/test_design_farley_scope_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "test-design" / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    return SKILL.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def flat(text: str) -> str:
    return text.replace("\n", " ")


def test_names_step_1_as_single_scope_resolution_authority(flat: str) -> None:
    # Collapse newlines before matching so a soft-wrapped phrase still hits.
    assert re.search(
        r"single\s+scope-resolution authority|one\s+scope-resolution authority",
        flat,
        re.IGNORECASE,
    )
