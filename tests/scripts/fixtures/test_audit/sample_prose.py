"""Fixture module for the test-shape audit: tests whose only assert is a
presence check on markdown text read directly from a .md file."""

import re
from pathlib import Path

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")


def test_phrase_is_in_skill_text():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


def test_phrase_is_not_in_skill_text():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" not in text


def test_formatted_name_is_in_skill_text():
    name = "plan"
    text = Path("docs/guide.md").read_text(encoding="utf-8")
    assert f"{name}" in text


def test_phrase_matches_regex_in_skill_text():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert re.search(r"phrase", text)


def test_phrase_is_absent_by_negated_regex_search():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert not re.search(r"phrase", text)


def test_both_phrases_are_in_skill_text():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text and "other" in text


def test_regex_match_is_not_none():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert re.match(r"phrase", text) is not None
