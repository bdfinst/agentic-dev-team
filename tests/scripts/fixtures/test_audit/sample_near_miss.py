"""Fixture module for the test-shape audit: two tests on the same markdown
file. Only the first has an assert that is purely a presence check."""

from pathlib import Path

import yaml

PLAN_MD = Path("plugins/dev-team/skills/plan/SKILL.md")


def test_name_label_is_in_text():
    text = PLAN_MD.read_text(encoding="utf-8")
    assert "name:" in text


def test_parsed_frontmatter_name_equals_plan():
    text = PLAN_MD.read_text(encoding="utf-8")
    frontmatter = yaml.safe_load(text.split("---")[1])
    assert "name:" in text
    assert frontmatter["name"] == "plan"
