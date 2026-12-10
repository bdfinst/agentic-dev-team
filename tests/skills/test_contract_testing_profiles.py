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

The Profile section of SKILL.md selects a profile for each protocol, and the
steps name test types and no tool that only a REST artifact needs.

No test starts a container."""

from __future__ import annotations

import re

import pytest
from contract_testing_profile_view import (
    GOLDEN_DIR,
    PROFILE_POINTER,
    PROFILES,
    PROTOCOLS,
    SKILL_FILE,
    _line_starting,
    procedure_view,
    profile_sections,
    resolve_pointers,
)
from skill_doc_helpers import h2_section, table_rows

MICROCKS_PROFILE = PROFILES / "microcks-only.md"
BEFORE_FILE = GOLDEN_DIR / "skill-before-profiles.txt"

# The protocols the skill supports, as the Protocol column of the Profile table
# names them.
SUPPORTED_PROTOCOLS = {"OpenAPI", "AsyncAPI", "GraphQL", "gRPC", "SOAP"}
# Tools that only a REST (OpenAPI) artifact needs, from the pins of the REST
# tool spike plus the tools its source requirements list as unverified.
REST_ONLY_TOOLS = (
    "spectral",
    "redocly",
    "oasdiff",
    "dredd",
    "schemathesis",
    "prism",
    "openapi-diff",
    "openapi-request-validator",
    "wiremock",
    "Criteo.OpenApi.Comparator",
    "LimeFlight.OpenAPI.Diff",
    "Microsoft.OpenApi",
    "nswag",
    "specmatic",
)
PROFILE_LINK = re.compile(r"\]\(references/profiles/([\w-]+\.md)\)")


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


def pointer_problems(
    pointers: list[tuple[str, str]], profile: str, sections: dict[str, str]
) -> list[str]:
    """Why the pointers in SKILL.md do not name each section of `profile` once.
    Empty when each section has exactly one pointer and no pointer names a
    section the profile lacks."""
    problems = []
    for anchor in sections:
        count = pointers.count((profile, anchor))
        if count == 0:
            problems.append(f"{anchor}: no pointer")
        elif count > 1:
            problems.append(f"{anchor}: {count} pointers")
    for name, anchor in pointers:
        if name == profile and anchor not in sections:
            problems.append(f"{anchor}: pointer to a section the profile lacks")
    return problems


def test_every_profile_section_is_pointed_to_once_from_the_skill(sections):
    pointers = PROFILE_POINTER.findall(SKILL_FILE.read_text(encoding="utf-8"))
    assert pointer_problems(pointers, MICROCKS_PROFILE.name, sections) == []


@pytest.mark.parametrize(
    ("pointers", "expected"),
    [
        ([("p.md", "a"), ("p.md", "b")], []),
        ([("p.md", "a")], ["b: no pointer"]),
        ([("p.md", "a"), ("p.md", "b"), ("p.md", "b")], ["b: 2 pointers"]),
        (
            [("p.md", "a"), ("p.md", "b"), ("p.md", "c")],
            ["c: pointer to a section the profile lacks"],
        ),
        ([("other.md", "a"), ("p.md", "a"), ("p.md", "b")], []),
    ],
)
def test_the_pointer_comparison_fails_on_a_missing_duplicate_or_unknown_pointer(
    pointers, expected
):
    sections = {"a": "text", "b": "text"}
    assert pointer_problems(pointers, "p.md", sections) == expected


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


def profile_table_problems(
    rows: list[dict[str, str]], existing_profiles: set[str]
) -> list[str]:
    """Why the Profile table does not map every supported protocol to a profile
    file that exists. Empty when each supported protocol is in exactly one row
    and each row links a profile in `existing_profiles`."""
    problems = []
    seen: list[str] = []
    for row in rows:
        seen += re.findall(r"\w+", re.sub(r"\(.*?\)", "", row["Protocol"]))
        link = PROFILE_LINK.search(row["Profile"])
        if link is None:
            problems.append(f"{row['Protocol']}: no profile link")
        elif link.group(1) not in existing_profiles:
            problems.append(f"{row['Protocol']}: no profile file {link.group(1)}")
    for protocol in sorted(SUPPORTED_PROTOCOLS):
        if seen.count(protocol) != 1:
            problems.append(f"{protocol}: in {seen.count(protocol)} rows")
    return problems


def skill_profile_rows() -> list[dict[str, str]]:
    return table_rows(h2_section(SKILL_FILE.read_text(encoding="utf-8"), "Profile"))


def test_every_protocol_maps_to_a_profile_file_that_exists():
    existing = {path.name for path in PROFILES.glob("*.md")}
    assert profile_table_problems(skill_profile_rows(), existing) == []


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda rows: rows[1].update(Profile="none"), "no profile link"),
        (
            lambda rows: rows[1].update(Profile="[x](references/profiles/gone.md)"),
            "no profile file gone.md",
        ),
        (lambda rows: rows[1].update(Protocol="AsyncAPI, gRPC, SOAP"), "GraphQL: in 0"),
        (
            lambda rows: rows[1].update(Protocol="AsyncAPI, gRPC, SOAP, OpenAPI"),
            "OpenAPI: in 2",
        ),
    ],
)
def test_the_profile_table_comparison_fails_on_a_broken_row(mutate, expected):
    rows = [dict(row) for row in skill_profile_rows()]
    mutate(rows)
    problems = profile_table_problems(rows, {"microcks-only.md"})
    assert any(expected in problem for problem in problems), problems


def rest_only_tools_named(text: str) -> list[str]:
    """The REST-only tool names that `text` names, as whole words."""
    return [
        tool
        for tool in REST_ONLY_TOOLS
        if re.search(rf"(?<![\w-]){re.escape(tool)}(?![\w-])", text, re.IGNORECASE)
    ]


def test_skill_names_no_rest_only_tool():
    assert rest_only_tools_named(SKILL_FILE.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("tool", REST_ONLY_TOOLS)
def test_the_tool_denylist_fails_on_a_seeded_bad_copy(tool):
    seeded = SKILL_FILE.read_text(encoding="utf-8").replace(
        "2. Detect other contract tools",
        f"2. Run {tool} on the spec. Detect other tools",
        1,
    )
    assert rest_only_tools_named(seeded) == [tool]


def test_a_missing_pointer_anchor_names_the_anchor_and_the_profile():
    pointer = "Apply the profile's [x](references/profiles/microcks-only.md#nope)."
    with pytest.raises(AssertionError, match=r"microcks-only\.md.*'nope'"):
        resolve_pointers(pointer)


def test_a_missing_line_prefix_names_the_prefix_and_the_file():
    with pytest.raises(AssertionError, match=r"'\| Missing \|'.*provider-tests\.md"):
        _line_starting("| Other |", "| Missing |", "provider-tests.md")
