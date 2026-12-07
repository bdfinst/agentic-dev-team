"""The test-design-advisor SKILL file exists (#534)."""

from __future__ import annotations

from _repo_root import REPO_ROOT

SKILL = (
    REPO_ROOT / "plugins" / "dev-team" / "skills" / "test-design-advisor" / "SKILL.md"
)


def test_advisor_skill_exists() -> None:
    assert SKILL.is_file()
