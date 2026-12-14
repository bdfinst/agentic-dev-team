"""Content contract for knowledge/contract-test-checklist.md and the shipped
checklist_parser.py that reads it.

Each check is a function over checklist text. The real checklist must pass it,
and a seeded-bad copy must fail it, so no check is one that cannot fail.
"""

from __future__ import annotations

import json
import re
import sys

import pytest
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR, PLUGIN_ROOT

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from checklist_parser import ChecklistError, load_checklist, main, parse_checklist

CHECKLIST = PLUGIN_ROOT / "knowledge" / "contract-test-checklist.md"
CORE = "Core"
REST = "REST"
REST_HEADING = f"\n## {REST}\n"
REQUIREMENT_IDS = (
    *(f"P-{n}" for n in range(1, 10)),
    *(f"C-{n}" for n in range(1, 7)),
    *(f"X-{n}" for n in range(1, 4)),
)

# Names of contract, lint, diff and fuzz tools. Checklist items stay protocol- and
# tool-neutral, so none of these may appear in an item.
TOOL_NAMES = (
    "microcks",
    "pact",
    "pactnet",
    "spectral",
    "redocly",
    "oasdiff",
    "openapi-diff",
    "dredd",
    "schemathesis",
    "prism",
    "specmatic",
    "wiremock",
    "nswag",
    "postman",
    "swagger",
)


def core_items(text: str):
    return [item for item in parse_checklist(text) if item.section == CORE]


def rest_items(text: str):
    return [item for item in parse_checklist(text) if item.section == REST]


def ids_missing_from_rest(text: str) -> set[str]:
    cited = {requirement for item in rest_items(text) for requirement in item.ids}
    return set(REQUIREMENT_IDS) - cited


def unknown_ids_in_rest(text: str) -> set[str]:
    cited = {requirement for item in rest_items(text) for requirement in item.ids}
    return cited - set(REQUIREMENT_IDS)


def without_id(text: str, requirement: str) -> str:
    """Return a copy whose REST section no longer cites `requirement`.

    The ID becomes `X-99` so that every cell still holds a valid ID.
    """
    head, rest = text.split(REST_HEADING)
    return head + REST_HEADING + re.sub(rf"\b{requirement}\b", "X-99", rest)


def missing_sides(items) -> set[str]:
    return {"consumer", "provider"} - {item.side for item in items}


def tool_names_in(items) -> list[tuple[str, str]]:
    found = []
    for item in items:
        for tool in TOOL_NAMES:
            pattern = rf"(?<![\w-]){re.escape(tool)}(?![\w-])"
            if re.search(pattern, f"{item.name} {item.evidence}", re.IGNORECASE):
                found.append((item.name, tool))
    return found


@pytest.fixture(scope="module")
def checklist_text() -> str:
    return CHECKLIST.read_text(encoding="utf-8")


def test_core_has_a_consumer_item_and_a_provider_item(checklist_text):
    assert missing_sides(core_items(checklist_text)) == set()


def test_core_without_provider_items_is_reported(checklist_text):
    kept = [line for line in checklist_text.splitlines() if "| provider |" not in line]
    assert missing_sides(core_items("\n".join(kept))) == {"provider"}


def test_no_item_names_a_tool(checklist_text):
    assert tool_names_in(parse_checklist(checklist_text)) == []


def test_an_item_that_names_a_tool_is_reported(checklist_text):
    seeded = (
        checklist_text
        + "\n## Extra\n\n| Name | Side | Evidence |\n| --- | --- | --- |\n"
        + "| Replay with Spectral | both | Run spectral lint. |\n"
    )
    assert tool_names_in(parse_checklist(seeded)) == [
        ("Replay with Spectral", "spectral")
    ]


def test_parser_returns_every_row_with_all_fields(checklist_text):
    core_table = checklist_text.split("\n## Core\n")[1].split(REST_HEADING)[0]
    rows = [line for line in core_table.splitlines() if line.startswith("| ")]
    items = core_items(checklist_text)
    assert len(items) == len(rows) - 2  # header and separator rows
    assert [item.name for item in items] == [
        row.split("|")[1].strip() for row in rows[2:]
    ]
    assert {item.side for item in items} == {"consumer", "provider", "both"}


GOOD_ROW = "| Consumer asserts only what it reads | consumer | Each expectation names a read part. |"


@pytest.mark.parametrize(
    ("bad_row", "message"),
    [
        ("| Item without evidence | consumer |  |", "Item without evidence"),
        ("| Item with bad side | client | Some evidence. |", "Item with bad side"),
        ("| Item with a cell short | consumer |", "Item with a cell short"),
        ("|  | consumer | Evidence with no name. |", "row 2"),
        (GOOD_ROW, "appears twice"),
    ],
)
def test_parser_fails_on_a_malformed_item_and_names_it(tmp_path, bad_row, message):
    path = tmp_path / "checklist.md"
    path.write_text(
        f"## Core\n\n| Name | Side | Evidence |\n| --- | --- | --- |\n{GOOD_ROW}\n{bad_row}\n",
        encoding="utf-8",
    )
    with pytest.raises(ChecklistError, match=re.escape(message)):
        load_checklist(path)


def test_parser_reads_requirement_ids_into_the_item(tmp_path):
    text = (
        "## REST\n\n| Name | Side | Evidence | Requirements |\n| --- | --- | --- | --- |\n"
        "| Closed responses | provider | A lint rule fails an open schema. | P-2, X-3 |\n"
    )
    (item,) = parse_checklist(text)
    assert (item.section, item.ids) == ("REST", ("P-2", "X-3"))


def test_parser_rejects_a_requirement_cell_that_is_not_an_id():
    text = (
        "## REST\n\n| Name | Side | Evidence | Requirements |\n| --- | --- | --- | --- |\n"
        "| Closed responses | provider | Evidence. | P-two |\n"
    )
    with pytest.raises(ChecklistError, match="Closed responses"):
        parse_checklist(text)


def test_items_inside_a_code_fence_are_not_items():
    text = (
        "## Core\n\n```markdown\n| Name | Side | Evidence |\n| --- | --- | --- |\n"
        "| Fenced item | consumer | Shown as an example. |\n```\n\n"
        f"| Name | Side | Evidence |\n| --- | --- | --- |\n{GOOD_ROW}\n"
    )
    assert [item.name for item in parse_checklist(text)] == [
        "Consumer asserts only what it reads"
    ]


def test_command_prints_every_item_as_json(capsys, checklist_text):
    assert main([str(CHECKLIST)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert [entry["name"] for entry in printed] == [
        item.name for item in parse_checklist(checklist_text)
    ]


def test_command_exits_1_and_names_the_item_for_a_malformed_checklist(tmp_path, capsys):
    path = tmp_path / "checklist.md"
    path.write_text(
        "## Core\n\n| Name | Side | Evidence |\n| --- | --- | --- |\n"
        "| Broken item | nobody | Evidence. |\n",
        encoding="utf-8",
    )
    assert main([str(path)]) == 1
    assert "Broken item" in capsys.readouterr().err


def test_every_requirement_id_is_cited_by_a_rest_item(checklist_text):
    assert ids_missing_from_rest(checklist_text) == set()


@pytest.mark.parametrize("requirement", REQUIREMENT_IDS)
def test_a_checklist_without_one_requirement_id_is_reported(
    checklist_text, requirement
):
    assert ids_missing_from_rest(without_id(checklist_text, requirement)) == {
        requirement
    }


def test_an_id_cited_outside_the_rest_section_is_not_counted(checklist_text):
    seeded = (
        without_id(checklist_text, "P-1")
        + "\n## Other\n\n| Name | Side | Evidence | Requirements |\n"
        + "| --- | --- | --- | --- |\n"
        + "| Item outside REST | both | Evidence. | P-1 |\n"
    )
    assert ids_missing_from_rest(seeded) == {"P-1"}


def test_rest_items_cite_only_known_requirement_ids(checklist_text):
    assert unknown_ids_in_rest(checklist_text) == set()
    assert unknown_ids_in_rest(checklist_text.replace("| P-2 |", "| P-20 |")) == {
        "P-20"
    }


def test_every_rest_item_cites_a_requirement_id(checklist_text):
    assert [item.name for item in rest_items(checklist_text) if not item.ids] == []


def test_rest_has_a_consumer_item_and_a_provider_item(checklist_text):
    assert missing_sides(rest_items(checklist_text)) == set()


def test_rest_without_consumer_items_is_reported(checklist_text):
    head, rest = checklist_text.split(REST_HEADING)
    kept = [line for line in rest.splitlines() if "| consumer |" not in line]
    seeded = head + REST_HEADING + "\n".join(kept)
    assert missing_sides(rest_items(seeded)) == {"consumer"}


def test_no_rest_item_names_a_tool(checklist_text):
    assert tool_names_in(rest_items(checklist_text)) == []


def test_a_rest_item_that_names_a_tool_is_reported(checklist_text):
    seeded = checklist_text + "| Lint with Spectral | provider | Run it. | P-2 |\n"
    assert tool_names_in(rest_items(seeded)) == [("Lint with Spectral", "spectral")]


def test_the_rest_section_leaves_the_core_items_unchanged(checklist_text):
    core_only = checklist_text.split(REST_HEADING)[0]
    assert core_items(core_only) == core_items(checklist_text)
    assert missing_sides(core_items(core_only)) == set()


MICROSERVICE_TESTING = PLUGIN_ROOT / "knowledge" / "microservice-testing.md"
CHECKS_HEADING = "## Contract test checks"


def checks_section(text: str) -> str:
    return text.split(CHECKS_HEADING, 1)[1].split("\n## ", 1)[0]


def repeated_item_texts(section: str, items) -> list[str]:
    """Item names and evidence sentences that the section repeats."""
    lowered = section.lower()
    return [
        field
        for item in items
        for field in (item.name, item.evidence)
        if field.lower() in lowered
    ]


@pytest.fixture(scope="module")
def checks_text() -> str:
    return checks_section(MICROSERVICE_TESTING.read_text(encoding="utf-8"))


def test_microservice_testing_links_to_the_checklist(checks_text):
    targets = re.findall(r"\]\(([^)#]+\.md)\)", checks_text)
    resolved = {(MICROSERVICE_TESTING.parent / target).resolve() for target in targets}
    assert CHECKLIST.resolve() in resolved


def test_microservice_testing_repeats_no_checklist_item(checks_text, checklist_text):
    assert repeated_item_texts(checks_text, parse_checklist(checklist_text)) == []


def test_a_repeated_item_in_the_section_is_reported(checks_text, checklist_text):
    items = parse_checklist(checklist_text)
    seeded = checks_text + "\n" + items[0].evidence
    assert repeated_item_texts(seeded, items) == [items[0].evidence]


TABLE_HEAD = "| Name | Side | Evidence |\n| --- | --- | --- |\n"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        pytest.param(
            f"## Core\n\n{TABLE_HEAD}{GOOD_ROW}\nLast item | consumer | No leading pipe. |\n",
            "without a leading pipe",
            id="trailing row without a leading pipe",
        ),
        pytest.param(
            "## Core\n\nName | Side | Evidence\n--- | --- | ---\nOnly item | consumer | Text. |\n",
            "without a leading pipe",
            id="whole table without leading pipes",
        ),
        pytest.param(
            f"## Core\n\n{TABLE_HEAD}{GOOD_ROW}\n\n```\nstray fence\n",
            "never closed",
            id="unclosed fence",
        ),
        pytest.param(
            f"## Core\n\n```` \n```\n````\n```\n\n{TABLE_HEAD}{GOOD_ROW}\n",
            "never closed",
            id="inner shorter fence does not close an outer fence",
        ),
        pytest.param(
            f"## Core\n\n| Name | Side | Evidence |\n| --- | --- |\n{GOOD_ROW}\n",
            "separator",
            id="separator with fewer cells than the header",
        ),
    ],
)
def test_parser_refuses_a_damaged_table_instead_of_skipping_it(text, message):
    with pytest.raises(ChecklistError, match=re.escape(message)):
        parse_checklist(text)


@pytest.mark.parametrize("heading", ["## Core ##", "  ## Core"])
def test_parser_reads_a_section_heading_in_atx_variants(heading):
    text = f"{heading}\n\n{TABLE_HEAD}{GOOD_ROW}\n"
    assert [item.section for item in parse_checklist(text)] == ["Core"]
