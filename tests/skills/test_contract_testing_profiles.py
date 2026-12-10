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

The REST profile skeleton maps each test type to its requirement IDs, its
checklist items, and its gating. REST tool names stay in the files that own
them, and the profile cites only checklist items that exist.

No test starts a container."""

from __future__ import annotations

import re
import sys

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
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    h2_section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from checklist_parser import load_checklist

MICROCKS_PROFILE = PROFILES / "microcks-only.md"
BEFORE_FILE = GOLDEN_DIR / "skill-before-profiles.txt"

# The protocols the skill supports, as the Protocol column of the Profile table
# names them.
SUPPORTED_PROTOCOLS = {"OpenAPI", "AsyncAPI", "GraphQL", "gRPC", "SOAP"}
# Tools that only a REST (OpenAPI) artifact needs: every tool the tool-stacks
# table names or installs, plus the tools its source requirements list as
# unverified.
REST_ONLY_TOOLS = (
    "spectral",
    "redocly",
    "oasdiff",
    "dredd",
    "schemathesis",
    "prism",
    "prism-docker",
    "openapi-diff",
    "openapi-request-validator",
    "wiremock",
    "Criteo.OpenApi.Comparator",
    "LimeFlight.OpenAPI.Diff",
    "Microsoft.OpenApi",
    "JsonSchema.Net",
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


TOOL_STACKS = SKILL_FILE.parent / "references" / "tool-stacks.md"
TOOL_STACK_KEYS = ("spring-boot", "node", "dotnet", "cli")


def tool_stack_tools(text: str) -> set[str]:
    """The tool names in the Tool column of each stack section of the table."""
    return {
        row["Tool"]
        for key in TOOL_STACK_KEYS
        for row in table_rows(h2_section(text, key))
    }


def test_every_tool_the_stacks_table_names_is_on_the_denylist():
    tools = tool_stack_tools(TOOL_STACKS.read_text(encoding="utf-8"))
    assert tools
    assert [t for t in sorted(tools) if not rest_only_tools_named(t)] == []


def test_the_stacks_denylist_check_fails_on_a_tool_the_denylist_lacks():
    table = "## node\n\n| Tool |\n| --- |\n| newtool |\n"
    tools = tool_stack_tools(table)
    assert [t for t in sorted(tools) if not rest_only_tools_named(t)] == ["newtool"]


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


REST_PROFILE = PROFILES / "rest.md"
CHECKLIST_FILE = PLUGIN_ROOT / "knowledge" / "contract-test-checklist.md"
CHECKLIST_LINK = re.compile(r"\[([^\]]+)\]\(([^)]*contract-test-checklist\.md)\)")
REQUIREMENT_ID = re.compile(r"[PCX]-\d+")
REST_REQUIREMENT_IDS = {
    *(f"P-{n}" for n in range(1, 10)),
    *(f"C-{n}" for n in range(1, 7)),
    *(f"X-{n}" for n in range(1, 4)),
}
GATING_VALUES = {"pre-merge", "scheduled only", "recommended"}
# The files that may name a REST tool: the REST profile, the tool stacks, and
# the REST references. Paths are relative to the skill directory.
REST_TOOL_HOMES = (
    "references/profiles/rest.md",
    "references/tool-stacks.md",
)
REST_TOOL_HOME_DIR = "references/rest/"
# A tool that a file names for a reason that is not a REST test: the file lists
# the other contract tools that a project can already use.
OTHER_TOOL_DETECTION = {"references/contract-artifacts.md": {"specmatic"}}


def stray_rest_tools(files: dict[str, str]) -> list[tuple[str, str]]:
    """`(file, tool)` for each REST-only tool that a file names outside the
    files that own those names. `files` maps a path relative to the skill
    directory to its text."""
    stray = []
    for name, text in files.items():
        if name in REST_TOOL_HOMES or name.startswith(REST_TOOL_HOME_DIR):
            continue
        exempt = OTHER_TOOL_DETECTION.get(name, set())
        stray += [
            (name, tool)
            for tool in rest_only_tools_named(text)
            if tool.lower() not in exempt
        ]
    return stray


def skill_directory_files() -> dict[str, str]:
    skill_dir = SKILL_FILE.parent
    return {
        path.relative_to(skill_dir).as_posix(): path.read_text(encoding="utf-8")
        for path in skill_dir.rglob("*")
        if path.suffix in {".md", ".py"} and "__pycache__" not in path.parts
    }


def test_no_file_outside_the_tool_homes_names_a_rest_only_tool():
    assert stray_rest_tools(skill_directory_files()) == []


@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        ("SKILL.md", "Run spectral.", [("SKILL.md", "spectral")]),
        (
            "references/consumer-tests.md",
            "Use Schemathesis.",
            [("references/consumer-tests.md", "schemathesis")],
        ),
        ("references/profiles/rest.md", "Run spectral.", []),
        ("references/tool-stacks.md", "Run spectral.", []),
        ("references/rest/lint.md", "Run spectral.", []),
        ("references/contract-artifacts.md", "| Specmatic |", []),
        (
            "references/contract-artifacts.md",
            "| Specmatic | and spectral |",
            [("references/contract-artifacts.md", "spectral")],
        ),
    ],
)
def test_the_tool_scan_fails_on_a_tool_name_outside_its_home(name, text, expected):
    assert stray_rest_tools({name: text}) == expected


def rest_profile_rows(text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(text, "Test types")) + table_rows(
        h2_section(text, "Recommended checks")
    )


def row_name(row: dict[str, str]) -> str:
    return next(iter(row.values()))


def rest_profile_problems(text: str) -> list[str]:
    """Why the REST profile does not map every REST requirement and checklist
    item to a row. Empty when each row cites checklist items that exist through
    a link that resolves, lists exactly the requirement IDs of those items, and
    has an allowed gating value, and when every REST requirement ID and every
    REST checklist item is in a row."""
    items = {i.name: i for i in load_checklist(CHECKLIST_FILE) if i.section == "REST"}
    problems = []
    ids_seen: set[str] = set()
    cited: set[str] = set()
    for row in rest_profile_rows(text):
        name = row_name(row)
        links = CHECKLIST_LINK.findall(row["Checklist items"])
        item_ids: set[str] = set()
        for item_name, target in links:
            if (PROFILES / target).resolve() != CHECKLIST_FILE.resolve():
                problems.append(f"{name}: link does not resolve: {target}")
            if item_name not in items:
                problems.append(f"{name}: unknown checklist item {item_name!r}")
            else:
                cited.add(item_name)
                item_ids.update(items[item_name].ids)
        row_ids = set(REQUIREMENT_ID.findall(row["Requirements"]))
        if row_ids != item_ids:
            problems.append(
                f"{name}: requirements {sorted(row_ids)} differ from the "
                f"items' {sorted(item_ids)}"
            )
        ids_seen |= row_ids
        if row["Gating"] not in GATING_VALUES:
            problems.append(f"{name}: gating {row['Gating']!r} is not allowed")
    problems += [f"{i}: no row" for i in sorted(REST_REQUIREMENT_IDS - ids_seen)]
    problems += [f"item {n!r}: not in a row" for n in sorted(set(items) - cited)]
    return problems


@pytest.fixture(scope="module")
def rest_profile_text() -> str:
    return REST_PROFILE.read_text(encoding="utf-8")


def test_the_rest_profile_maps_every_requirement_and_checklist_item(rest_profile_text):
    assert rest_profile_problems(rest_profile_text) == []


LINK = "../../../../knowledge/contract-test-checklist.md"
CONSUMER_REQUEST_ROW = (
    f"| Consumer request validation | C-1 | "
    f"[Client requests conform to the spec]({LINK}) | pre-merge |\n"
)


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            "[Client requests conform to the spec]",
            "[Client requests conform]",
            "unknown checklist item 'Client requests conform'",
        ),
        ("| scheduled only |", "| sometimes |", "gating 'sometimes' is not allowed"),
        ("| P-7, P-8, P-9 |", "| P-7, P-8 |", "differ from the items'"),
        (
            CONSUMER_REQUEST_ROW,
            "",
            "C-1: no row",
        ),
        (
            f"[Response schemas are closed]({LINK})",
            "[Response schemas are closed](../knowledge/contract-test-checklist.md)",
            "does not resolve",
        ),
    ],
)
def test_the_profile_comparison_fails_on_a_broken_row(
    rest_profile_text, old, new, expected
):
    assert old in rest_profile_text
    problems = rest_profile_problems(rest_profile_text.replace(old, new, 1))
    assert any(expected in problem for problem in problems), problems


def test_a_checklist_item_left_out_of_every_row_is_reported(rest_profile_text):
    seeded = rest_profile_text.replace(
        f"; [Client handles each documented error response]({LINK})", "", 1
    )
    problems = rest_profile_problems(seeded)
    assert (
        "item 'Client handles each documented error response': not in a row" in problems
    )


def test_only_the_live_provider_check_is_scheduled_and_every_other_type_gates(
    rest_profile_text,
):
    rows = table_rows(h2_section(rest_profile_text, "Test types"))
    assert {row_name(row).lower(): row["Gating"] for row in rows} == {
        "spec lint": "pre-merge",
        "breaking-change diff": "pre-merge",
        "provider conformance": "pre-merge",
        "provider fuzzing": "pre-merge",
        "consumer request validation": "pre-merge",
        "consumer tolerance": "pre-merge",
        "live provider check": "scheduled only",
    }


def test_the_profile_lists_the_test_types_that_the_skill_names(rest_profile_text):
    skill = h2_section(SKILL_FILE.read_text(encoding="utf-8"), "Profile")
    named = re.search(r"A test type is one of: (.+?)\.", skill)
    assert named is not None
    rows = table_rows(h2_section(rest_profile_text, "Test types"))
    assert [row_name(row).lower() for row in rows] == named.group(1).split(", ")


def test_the_failure_shape_has_what_where_and_next_step(rest_profile_text):
    shape = h2_section(rest_profile_text, "Failure shape")
    parts = re.findall(r"^\d\. ([^:]+):", shape, re.MULTILINE)
    assert parts == ["What failed", "Where in the spec", "Next step"]
