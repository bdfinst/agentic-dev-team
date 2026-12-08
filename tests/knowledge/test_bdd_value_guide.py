"""Content contract for the BDD value-decision guide (epic #443, issue
#435). A reusable rubric for when BDD/Gherkin adds value vs. ceremony
overhead.

Ported from tests/knowledge/bdd_value_guide_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

GUIDE = (
    REPO_ROOT
    / "plugins"
    / "dev-team"
    / "knowledge"
    / "references"
    / "bdd-value-guide.md"
)


@pytest.fixture(scope="module")
def text() -> str:
    return GUIDE.read_text(encoding="utf-8")


def test_bdd_value_guide_md_exists() -> None:
    assert GUIDE.is_file()


# contract-pin: schema-field: binding_mode values none|xunit-with-annotations|bdd-runner
def test_recommendation_mapping_defines_all_three_binding_modes(text: str) -> None:
    # The score-band table maps each yes-count to one backticked binding mode.
    modes = set(
        re.findall(r"^\|[^|\n]*\byes\b[^|\n]*\| `([^`]+)` \|", text, re.MULTILINE)
    )
    assert modes == {"bdd-runner", "xunit-with-annotations", "none"}
