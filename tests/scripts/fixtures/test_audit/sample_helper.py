"""Fixture module for the test-shape audit: markdown text that reaches the
test through a loader helper instead of a direct read_text() call."""

from pathlib import Path

import pytest


def load_guide() -> str:
    return Path("docs/guide.md").read_text(encoding="utf-8")


def fetch_document_text() -> str:
    """Same job under a different name."""
    return load_guide()


@pytest.fixture
def guide_text() -> str:
    return load_guide()


def test_phrase_is_in_text_from_helper():
    text = load_guide()
    assert "phrase" in text


def test_phrase_is_in_text_from_renamed_helper():
    assert "phrase" in fetch_document_text()


def test_phrase_is_in_text_from_fixture(guide_text):
    assert "phrase" in guide_text
