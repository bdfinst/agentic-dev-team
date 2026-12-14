"""Fixture module for the test-shape audit: a prose pin whose name repeats
across three modules."""

from pathlib import Path

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")


def test_phrase_is_in_skill_text():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


def test_name_that_repeats_in_only_two_modules(x):
    assert x == 1
