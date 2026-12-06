"""Fixture module for the test-shape audit: how markdown text, markdown
paths, and parsed data flow through names, calls, loops, and unpacking."""

import io
import json
from pathlib import Path

import yaml

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")
DOC_PATH = "docs/guide.md"
DOCS_DIR = Path("docs")


def test_yaml_safe_load_field_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    fm = yaml.safe_load(text.split("---")[1])
    assert "allowed-tools" in fm


def test_json_load_key_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    data = json.load(io.StringIO(text))
    assert "key" in data


def test_yaml_safe_load_all_document_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    documents = list(yaml.safe_load_all(text))
    assert "key" in documents


def test_phrase_is_in_text_read_through_a_wrapped_path_name():
    text = Path(DOC_PATH).read_text(encoding="utf-8")
    assert "phrase" in text


def test_phrase_is_in_text_read_through_a_joined_path_name():
    for name in ("guide.md", "other.md"):
        text = (DOCS_DIR / name).read_text(encoding="utf-8")
        assert "phrase" in text


def test_every_line_assert_is_a_presence_check():
    text = SKILL_MD.read_text(encoding="utf-8")
    for line in text.splitlines():
        assert "phrase" in line


def test_unpacked_body_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    _, body = text.split("---", 1)
    assert "phrase" in body


def test_starred_unpacking_binds_every_name():
    text = SKILL_MD.read_text(encoding="utf-8")
    head, *rest = text.split("---")
    assert "phrase" in head
    assert "other" in rest
