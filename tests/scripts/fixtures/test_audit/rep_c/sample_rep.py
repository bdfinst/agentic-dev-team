"""Fixture module for the test-shape audit: a prose pin whose name repeats
across three modules."""

import re
from pathlib import Path

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")


def test_phrase_is_in_skill_text():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


def test_phrase_search_is_not_none():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert re.search("phrase", text) is not None
