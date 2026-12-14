"""Fixture module for the test-shape audit: which functions count as tests.
Test* class methods and async tests are audited; other classes are not."""

from pathlib import Path

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")


class TestGuide:
    def test_method_phrase_is_in_text(self):
        text = SKILL_MD.read_text(encoding="utf-8")
        assert "phrase" in text

    def helper_without_the_test_prefix(self):
        text = SKILL_MD.read_text(encoding="utf-8")
        assert "phrase" in text


class Guide:
    def test_method_of_a_class_not_named_test(self):
        text = SKILL_MD.read_text(encoding="utf-8")
        assert "phrase" in text


async def test_async_phrase_is_in_text():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text
