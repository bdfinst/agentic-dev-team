"""The microcks-only profile of the contract-testing skill.

The Microcks-specific step text moved out of SKILL.md into
`references/profiles/microcks-only.md` and SKILL.md points to it. These tests
show the move changed nothing a run reads:

- The procedure view of each artifact type (AsyncAPI, GraphQL, gRPC, SOAP and
  REST) equals the golden file recorded from the skill before the move. The
  view is built by `contract_testing_profile_view`; its docstring says why it,
  and not a generated test, is the byte-stable evidence.
- Each profile section is a byte-for-byte copy of text in the pre-change
  SKILL.md, kept as `golden/skill-before-profiles.txt`, and that text no longer
  stays in SKILL.md.

No test starts a container."""

from __future__ import annotations

import pytest
from contract_testing_profile_view import (
    GOLDEN_DIR,
    PROFILE_POINTER,
    PROFILES,
    PROTOCOLS,
    SKILL_FILE,
    procedure_view,
    profile_sections,
)

MICROCKS_PROFILE = PROFILES / "microcks-only.md"
BEFORE_FILE = GOLDEN_DIR / "skill-before-profiles.txt"


def moved_text_problems(sections: dict[str, str], before: str, now: str) -> list[str]:
    """Why a profile's sections are not text that moved from `before` to the
    profile. Empty when each section is a non-empty byte copy of text in
    `before` and `now` no longer holds it."""
    if not sections:
        return ["the profile has no section"]
    problems = []
    for anchor, body in sections.items():
        if not body:
            problems.append(f"{anchor}: empty")
        elif body not in before:
            problems.append(f"{anchor}: not a byte copy of the pre-change text")
        elif body in now:
            problems.append(f"{anchor}: still in SKILL.md")
    return problems


@pytest.fixture(scope="module")
def sections() -> dict[str, str]:
    return profile_sections(MICROCKS_PROFILE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("protocol", sorted(PROTOCOLS))
def test_artifact_type_procedure_equals_the_golden_recorded_before_the_move(protocol):
    golden = (GOLDEN_DIR / f"{protocol}.txt").read_text(encoding="utf-8")
    assert procedure_view(protocol) == golden


def test_profile_sections_are_byte_copies_of_the_pre_change_skill_text(sections):
    assert (
        moved_text_problems(
            sections,
            BEFORE_FILE.read_text(encoding="utf-8"),
            SKILL_FILE.read_text(encoding="utf-8"),
        )
        == []
    )


def test_every_profile_section_is_pointed_to_once_from_the_skill(sections):
    pointers = PROFILE_POINTER.findall(SKILL_FILE.read_text(encoding="utf-8"))
    assert sorted(pointers) == sorted(
        (MICROCKS_PROFILE.name, anchor) for anchor in sections
    )


@pytest.mark.parametrize(
    ("body", "now", "expected"),
    [
        ("Detect it.", "Other text.", []),
        ("Detect  it.", "Other text.", ["a: not a byte copy of the pre-change text"]),
        ("Detect it.", "1. Detect it.", ["a: still in SKILL.md"]),
        ("", "Other text.", ["a: empty"]),
    ],
)
def test_the_byte_comparison_fails_on_an_altered_copy_or_a_leftover(
    body, now, expected
):
    assert moved_text_problems({"a": body}, "1. Detect it.", now) == expected


def test_the_byte_comparison_fails_when_a_profile_has_no_section():
    assert moved_text_problems({}, "text", "text") == ["the profile has no section"]
