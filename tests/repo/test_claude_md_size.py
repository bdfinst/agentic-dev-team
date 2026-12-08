"""Tests for plugins/dev-team/CLAUDE.md size + pointer discipline.

Ported from tests/repo/claude_md_size_tests.bats (#673).
"""

from __future__ import annotations

import re
from pathlib import Path

CLAUDE = Path(__file__).resolve().parents[2] / "plugins" / "dev-team" / "CLAUDE.md"


def test_claude_md_is_under_5000_characters() -> None:
    text = CLAUDE.read_text()
    assert len(text) < 5001, f"CLAUDE.md is {len(text)} chars, must be under 5001"


def _link_targets() -> set[Path]:
    """Files the markdown links in CLAUDE.md point at, resolved against it."""
    links = re.findall(r"\]\(([^)#\s]+)\)", CLAUDE.read_text())
    return {(CLAUDE.parent / link).resolve() for link in links}


def test_claude_md_references_skills_registry() -> None:
    registry = CLAUDE.parent / "knowledge" / "skills-registry.md"
    assert registry.is_file()
    assert registry in _link_targets()


def test_claude_md_references_request_processing_flow() -> None:
    flow = CLAUDE.parent / "knowledge" / "request-processing-flow.md"
    assert flow.is_file()
    assert flow in _link_targets()


def test_claude_md_does_not_contain_full_skills_registry_table() -> None:
    # The full table has 45+ rows; if the pointer replaced it, only 2 rows max.
    count = len(re.findall(r"\| `/", CLAUDE.read_text()))
    assert count <= 2
