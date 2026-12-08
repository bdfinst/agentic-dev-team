"""Structure of contract-testing/SKILL.md: frontmatter, arguments, gate order,
stop table, size, and reference links. Every check reads a parsed structure
through skill_doc_helpers."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    frontmatter_fields,
    h2_section,
    parse_arguments_section,
    table_rows,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
MAX_SKILL_LINES = 150

EXPECTED_ARGUMENTS = {"<component>", "--unattended", "--approved", "--include-writes"}
# Gate order named by the plan: later gates must hold a higher step number.
GATE_ORDER = ["component", "preflight", "roles", "artifact approval", "write"]
STOP_RESULTS = {"not-run", "draft-only", "blocked"}
ALL_RESULTS = {"passed", "draft-only", "blocked", "not-run", "failed"}

STEP_HEADING = re.compile(r"^### (\d+)\. (.+)$", re.MULTILINE)
ARGUMENT_BULLET = re.compile(r"^- (?:Positional: )?`([^`\s]+)", re.MULTILINE)
RESULT_LINE = re.compile(r"contract-testing-result: ([^`]+)")


@pytest.fixture(scope="module")
def text() -> str:
    return SKILL_FILE.read_text(encoding="utf-8")


def step_numbers(text: str) -> dict[str, int]:
    """Step number by lower-cased step title."""
    steps = h2_section(text, "Steps")
    return {title.strip().lower(): int(n) for n, title in STEP_HEADING.findall(steps)}


def test_frontmatter_declares_a_user_invocable_contract_testing_skill(text):
    # contract-pin: frontmatter: name and user-invocable
    fields = frontmatter_fields(text)
    assert fields["name"] == "contract-testing"
    assert fields["user-invocable"] == "true"


def test_parse_arguments_holds_the_four_arguments(text):
    found = set(ARGUMENT_BULLET.findall(parse_arguments_section(text)))
    assert found == EXPECTED_ARGUMENTS


def test_gates_run_in_the_planned_order(text):
    numbers = step_numbers(text)
    # contract-pin: anchor: gate step titles
    missing = [gate for gate in GATE_ORDER if gate not in numbers]
    assert missing == []
    in_order = [numbers[gate] for gate in GATE_ORDER]
    assert in_order == sorted(set(in_order))


def test_stop_table_gives_a_result_line_for_each_stop_result(text):
    rows = table_rows(h2_section(text, "Stop conditions"))
    results = {
        match.group(1).strip()
        for row in rows
        if (match := RESULT_LINE.search(row["Result line"]))
    }
    assert STOP_RESULTS <= results


def test_stop_table_rows_name_a_next_command(text):
    rows = table_rows(h2_section(text, "Stop conditions"))
    assert rows
    assert [row["Condition"] for row in rows if not row["Next command"]] == []


def test_final_line_names_every_result_value(text):
    # contract-pin: schema-field: contract-testing-result values
    final = h2_section(text, "Final line")
    union = re.search(r"contract-testing-result: <([^>]+)>", final)
    assert union is not None
    assert set(union.group(1).split("|")) == ALL_RESULTS


def test_skill_stays_within_the_line_budget(text):
    assert len(text.splitlines()) <= MAX_SKILL_LINES


def test_every_reference_file_is_linked_from_the_skill(text):
    unlinked = [
        ref.name
        for ref in sorted((SKILL_DIR / "references").glob("*.md"))
        if f"references/{ref.name}" not in text
    ]
    assert unlinked == []
