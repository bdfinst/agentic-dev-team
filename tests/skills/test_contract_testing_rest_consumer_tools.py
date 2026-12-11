"""The documented REST consumer rules and the real request validation tool.

`references/rest/consumer-tests.md` documents the checks, the variants, the
mutation rows, the report, and the tool for each stack. These tests show that:

- the documented checks, variants, and mutation rows are the ones that the
  evaluator and the client modes have, and the mutation section links to the
  shared rules and adds only its rows;
- the report examples are what the evaluator prints;
- the documented tool for each stack is the one that tool-stacks suggests; and
- Prism, the suggested tool of the `node` stack, agrees with the evaluator on the
  requests that a client sends, gives the signal that the doc names, and serves
  the documented error example that the tolerance run serves.

The Prism tests skip when the tool is absent and `CI` is unset. With `CI` set and
the tool absent, they fail.
"""

from __future__ import annotations

import re

from contract_testing_consumer_client import (
    MODES,
    OMITS_REQUIRED_FIELD,
    TOLERANT,
)
from contract_testing_consumer_evaluator import (
    CHECKS,
    NOT_APPLICABLE,
    VARIANTS,
    tolerance_check,
)
from contract_testing_consumer_support import (
    CONSUMER_DOC,
    PROVIDER_DOC,
    ROWS,
    TOOL_STACKS,
    run_mode,
)
from skill_doc_helpers import h2_section, headings_outside_code, table_rows

DOC_TEXT = CONSUMER_DOC.read_text(encoding="utf-8")
NUMBERED_STEP = re.compile(r"^\d+\. ", re.MULTILINE)
STACKS = ("node", "spring-boot", "dotnet", "cli")
REQUEST_TYPE = "Consumer request validation"
TOLERANCE_TYPE = "Consumer tolerance"


def unquoted(row: dict[str, str]) -> dict[str, str]:
    return {key: value.strip("`") for key, value in row.items()}


def documented(section: str, key: str) -> dict[str, dict[str, str]]:
    return {
        row[key]: row
        for row in map(unquoted, table_rows(h2_section(DOC_TEXT, section)))
    }


def text_blocks(name: str) -> list[list[str]]:
    """The `text` fenced blocks of the `## <name>` section of the doc, each as lines."""
    section = re.search(
        rf"^## {name}\n(.*?)(?=^## |\Z)", DOC_TEXT, re.DOTALL | re.MULTILINE
    )
    return [
        block.strip().splitlines()
        for block in re.findall(r"```text\n(.*?)```", section[1], re.DOTALL)
    ]


def suggested_tools() -> dict[str, tuple[str, str, str]]:
    """Each stack key to the suggested request validation tool, the suggested
    tolerance tool, and the pin of the first."""
    text = TOOL_STACKS.read_text(encoding="utf-8")
    found = {}
    for key in STACKS:
        tools = {
            row["Test type"]: (row["Tool"], row["Pin"])
            for row in table_rows(h2_section(text, key))
            if row["Role"] == "suggested"
        }
        request, tolerance = tools[REQUEST_TYPE], tools[TOLERANCE_TYPE]
        found[key] = (request[0], tolerance[0], request[1])
    return found


# --- the documented checks, variants, and mutation rows ------------------------


def test_the_documented_checks_and_the_evaluator_name_the_same_checks():
    assert set(documented("Checks", "Check")) == set(CHECKS)


def test_each_documented_requirement_and_fix_hint_is_the_one_the_evaluator_uses():
    for name, row in documented("Checks", "Check").items():
        assert row["Requirement"] == CHECKS[name].requirement
        assert row["Fix hint"] == CHECKS[name].hint


def test_the_documented_variants_are_the_five_of_the_evaluator_in_its_order():
    rows = documented("Tolerance tests", "Variant")
    assert list(rows) == list(VARIANTS)
    for name, row in rows.items():
        assert row["Requirement"] == CHECKS[tolerance_check(name)].requirement
        assert row["Not applicable when"].lower().rstrip(".") == NOT_APPLICABLE[name]


def test_each_mutation_row_is_a_client_mode_that_must_fail_the_check_that_it_names():
    rows = documented("Mutations", "Mutation")
    assert set(rows) == set(MODES) - {TOLERANT}
    for mode, (check, _) in ROWS.items():
        assert rows[mode]["Expected failing check"] == check


def test_the_mutation_section_links_to_the_shared_rules_and_adds_only_its_rows():
    section = h2_section(DOC_TEXT, "Mutations")
    assert "(provider-tests.md#mutations)" in section
    assert "Mutations" in headings_outside_code(
        PROVIDER_DOC.read_text(encoding="utf-8"), 2
    )
    assert NUMBERED_STEP.search(section) is None


def test_the_report_examples_are_what_the_evaluator_prints():
    failing, passing = text_blocks("Failure message")
    assert failing == run_mode(OMITS_REQUIRED_FIELD).lines()
    assert passing == run_mode(TOLERANT).lines()


def test_the_tools_table_names_the_tools_that_tool_stacks_suggests():
    rows = documented("Tools", "Stack")
    assert {
        stack: (row["Request validation"], row["Tolerance"])
        for stack, row in rows.items()
    } == {stack: tools[:2] for stack, tools in suggested_tools().items()}


def prism_signals() -> dict[str, str]:
    """Each request check to the signal that the doc says Prism gives for it."""
    tools = h2_section(DOC_TEXT, "Tools")
    return {
        row["Check"]: row["Prism signal"]
        for row in map(
            unquoted, table_rows(tools[tools.index("| Check | Prism signal |") :])
        )
    }
