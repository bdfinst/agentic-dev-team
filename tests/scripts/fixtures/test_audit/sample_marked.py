"""Fixture module for the test-shape audit: prose-pin tests carrying
contract-pin marker comments in each placement and category."""

from pathlib import Path

import pytest

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")


# contract-pin: allowed-tools: Bash(gh)
def test_marker_above_the_def():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


# contract-pin: path: hooks/py.sh
@pytest.mark.usefixtures("tmp_path")
def test_marker_above_the_decorator():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


# contract-pin:
def test_marker_with_no_category():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


# contract-pin: important: keep
def test_marker_with_an_unknown_category():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


# contract-pin: path:
def test_marker_with_an_empty_detail():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


# contract-pin: command: gh pr merge


def test_marker_separated_from_the_def_by_a_blank_line():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


def test_no_marker():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text
