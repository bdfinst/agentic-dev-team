"""Structure of contract-testing/references/consumer-tests.md: the per-stack
setup table, the three assertions, and the mutation table. No test starts a
container."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import PLUGIN_ROOT, h2_section, table_rows

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
CONSUMER_FILE = SKILL_DIR / "references" / "consumer-tests.md"
TOOLS_FILE = SKILL_DIR / "references" / "tool-detection.md"

# Stack rows that name no Testcontainers module. `cli` is the one of them that
# a consumer test runs on; `container-runtime` is only a preflight check.
NO_MODULE_STACK = "cli"
MODULE_STACKS = ["spring-boot", "node", "go", "dotnet"]
NON_MODULE_ROWS = {NO_MODULE_STACK, "container-runtime"}
# Table order: a failed assertion ends the test, so each mutation must reach its
# own check before the behavior assertion runs.
ASSERTIONS = ["Mock invoked", "Request conforms", "Consumer behavior"]
# What the "Expected failing check" cell of a mutation row must name, per
# assertion that a mutation targets.
MUTATED_CHECKS = {"request": "Request conforms", "mock-invoked": "Mock invoked"}
MUTATION_COLUMNS = ["Mutation", "Target", "Expected failing check", "Restore"]
SCRATCH_TARGET = "scratch copy"
# Path words that mark a production or hand-written location.
PRODUCTION_PATH = re.compile(
    r"(?:\b(?:src|app|lib|main|pkg|cmd)/)|\bproduction\b|\bhand-written\b",
    re.IGNORECASE,
)


@pytest.fixture(scope="module")
def consumer_text() -> str:
    return CONSUMER_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def tools_text() -> str:
    return TOOLS_FILE.read_text(encoding="utf-8")


def module_stacks(tools_text: str) -> list[str]:
    """Stacks of the tool table that have a Testcontainers module row."""
    rows = table_rows(h2_section(tools_text, "Tools"))
    return [row["Stack"] for row in rows if row["Stack"] not in NON_MODULE_ROWS]


def setup_rows(consumer_text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(consumer_text, "Setup by stack"))


def setup_stack_problems(rows: list[dict[str, str]], expected: list[str]) -> list[str]:
    """Why the setup rows do not cover `expected`, in order. Empty when they do."""
    stacks = [row["Stack"] for row in rows]
    if stacks != expected:
        return [f"stacks {stacks} differ from {expected}"]
    return [f"{row['Stack']}: empty Setup" for row in rows if not row["Setup"]]


def mutation_rows(consumer_text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(consumer_text, "Mutations"))


def mutation_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the mutation rows break the consumer mutation contract. Empty when
    there are exactly two rows with a scratch-copy target, a non-empty restore,
    and failing checks that name two different assertions."""
    if len(rows) != 2:
        return [f"expected 2 mutation rows, got {len(rows)}"]
    problems = []
    for row in rows:
        name = row["Mutation"]
        if SCRATCH_TARGET not in row["Target"].lower():
            problems.append(f"{name}: Target is not a scratch copy")
        if PRODUCTION_PATH.search(row["Target"]):
            problems.append(f"{name}: Target names a production path")
        for column in ("Expected failing check", "Restore"):
            if not row[column]:
                problems.append(f"{name}: empty {column}")
    named = [
        [key for key in MUTATED_CHECKS if key in row["Expected failing check"].lower()]
        for row in rows
    ]
    if any(len(keys) != 1 for keys in named):
        problems.append(f"each failing check must name one assertion: {named}")
    elif named[0] == named[1]:
        problems.append(f"both rows name the {named[0][0]} check")
    return problems


def test_tool_table_lists_the_four_module_stacks(tools_text):
    assert module_stacks(tools_text) == MODULE_STACKS


def test_setup_table_covers_each_module_stack_then_the_no_module_path(consumer_text):
    expected = [*MODULE_STACKS, NO_MODULE_STACK]
    assert setup_stack_problems(setup_rows(consumer_text), expected) == []


def test_each_module_setup_names_the_module_that_tool_detection_lists(
    consumer_text, tools_text
):
    tools = {
        row["Stack"]: row["Tool"].strip("`")
        for row in table_rows(h2_section(tools_text, "Tools"))
    }
    setup = {row["Stack"]: row["Setup"] for row in setup_rows(consumer_text)}
    missing = {
        stack: tools[stack]
        for stack in MODULE_STACKS
        if tools[stack] not in setup.get(stack, "")
    }
    assert missing == {}


@pytest.mark.parametrize(
    ("stacks", "expected"),
    [
        (["node", "cli"], ["spring-boot", "node", "cli"]),
        (["spring-boot", "node", "cli"], ["node", "cli"]),
        (["cli", "node"], ["node", "cli"]),
        (["node"], ["node", "cli"]),
    ],
)
def test_setup_check_flags_a_missing_extra_reordered_or_cli_less_stack_list(
    stacks, expected
):
    rows = [{"Stack": stack, "Setup": "x"} for stack in stacks]
    assert setup_stack_problems(rows, expected) == [
        f"stacks {stacks} differ from {expected}"
    ]


def test_setup_check_flags_a_stack_with_no_setup_text():
    rows = [{"Stack": "node", "Setup": ""}, {"Stack": "cli", "Setup": "y"}]
    assert setup_stack_problems(rows, ["node", "cli"]) == ["node: empty Setup"]


def test_setup_check_accepts_matching_stacks_with_setup_text():
    rows = [{"Stack": "node", "Setup": "x"}, {"Stack": "cli", "Setup": "y"}]
    assert setup_stack_problems(rows, ["node", "cli"]) == []


def test_module_stacks_skip_the_cli_and_runtime_rows():
    text = (
        "## Tools\n\n| Stack | Tool |\n| --- | --- |\n| go | a |\n| cli | b |\n"
        "| container-runtime | c |\n"
    )
    assert module_stacks(text) == ["go"]


# contract-pin: schema-field: assertion names and order
def test_assertions_table_lists_the_three_assertions_in_order(consumer_text):
    rows = table_rows(h2_section(consumer_text, "Assertions"))
    assert [row["Assertion"] for row in rows] == ASSERTIONS


# contract-pin: schema-field: mutation table columns
def test_mutation_table_has_the_planned_columns(consumer_text):
    rows = mutation_rows(consumer_text)
    assert rows
    assert list(rows[0]) == MUTATION_COLUMNS


def test_mutation_table_holds_two_scratch_copy_mutations(consumer_text):
    assert mutation_problems(mutation_rows(consumer_text)) == []


GOOD_ROW = {
    "Mutation": "m",
    "Target": "A scratch copy of the generated test.",
    "Expected failing check": "The request assertion.",
    "Restore": "Delete the scratch copy.",
}


MOCK_ROW = {**GOOD_ROW, "Expected failing check": "The mock-invoked assertion."}


def row_with(**changes: str) -> dict[str, str]:
    return {**GOOD_ROW, **changes}


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([GOOD_ROW, MOCK_ROW], []),
        ([GOOD_ROW], ["expected 2 mutation rows, got 1"]),
        ([GOOD_ROW, MOCK_ROW, MOCK_ROW], ["expected 2 mutation rows, got 3"]),
        (
            [row_with(Target="The generated test."), MOCK_ROW],
            ["m: Target is not a scratch copy"],
        ),
        (
            [row_with(Target="A scratch copy of src/main/Client.java"), MOCK_ROW],
            ["m: Target names a production path"],
        ),
        (
            [row_with(Target="A scratch copy of a hand-written file"), MOCK_ROW],
            ["m: Target names a production path"],
        ),
        (
            [row_with(**{"Expected failing check": ""}), MOCK_ROW],
            [
                "m: empty Expected failing check",
                "each failing check must name one assertion: [[], ['mock-invoked']]",
            ],
        ),
        ([GOOD_ROW, {**MOCK_ROW, "Restore": ""}], ["m: empty Restore"]),
        (
            [GOOD_ROW, GOOD_ROW],
            ["both rows name the request check"],
        ),
        (
            [
                row_with(Target="The generated test."),
                {**MOCK_ROW, "Restore": ""},
            ],
            ["m: Target is not a scratch copy", "m: empty Restore"],
        ),
        ([row_with(Target="A SCRATCH COPY of the generated test."), MOCK_ROW], []),
        (
            [
                row_with(Target="A scratch copy of the production client"),
                MOCK_ROW,
            ],
            ["m: Target names a production path"],
        ),
        (
            [row_with(Target="A scratch copy of app/client.py"), MOCK_ROW],
            ["m: Target names a production path"],
        ),
    ],
)
def test_mutation_check_flags_each_way_a_row_breaks_the_contract(rows, expected):
    assert mutation_problems(rows) == expected
