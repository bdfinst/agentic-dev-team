"""Fixture module for the test-shape audit: presence checks on markdown text
that sit beside a behavior helper, so the test is not a prose pin."""

from pathlib import Path

import pytest

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")


def assert_text_is_wellformed(text):
    return text


def test_phrase_is_in_text_with_an_assert_helper_call():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert_text_is_wellformed(text)
    assert "phrase" in text


def test_phrase_is_in_text_inside_a_raises_block():
    text = SKILL_MD.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        assert "phrase" in text


def test_phrase_in_text_and_a_length_check_in_one_assert():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text and len(text) > 3
