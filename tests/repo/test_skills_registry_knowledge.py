"""Tests for the skills-registry knowledge file extraction.

Ported from tests/repo/skills_registry_knowledge_tests.bats (issue #671).
"""

from __future__ import annotations

from pathlib import Path

SKILLS_REG = (
    Path(__file__).resolve().parents[2]
    / "plugins"
    / "dev-team"
    / "knowledge"
    / "skills-registry.md"
)


def test_skills_registry_md_exists() -> None:
    assert SKILLS_REG.is_file()


def _registry_skill_path(command: str) -> Path:
    """The SKILL.md path in the registry row whose command cell is `command`."""
    for line in SKILLS_REG.read_text().splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells[0] == f"`{command}`":
            return SKILLS_REG.parents[1] / cells[1].strip("`")
    raise AssertionError(f"no registry row for {command}")


def test_skills_registry_md_contains_the_build_command_with_its_file_path() -> None:
    assert _registry_skill_path("/build").is_file()


def test_skills_registry_md_contains_the_test_improve_command() -> None:
    assert _registry_skill_path("/test-improve").is_file()
