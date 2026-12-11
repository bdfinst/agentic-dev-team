"""The REST provider diff of the contract-testing skill.

`references/rest/diff-tests.md` defines each breaking class and holds the severity
file that the skill writes to the user's repo. The real diff tool decides what
breaks; these tests check only that the documented classes, severity file, and
per-stack commands agree with the tool-stacks table.
"""

from __future__ import annotations

import json
import re

from skill_doc_helpers import (
    PLUGIN_ROOT,
    REPO_ROOT,
    h2_section,
    section_outside_code,
    table_rows,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
DIFF_DOC = SKILL_DIR / "references" / "rest" / "diff-tests.md"
TOOL_STACKS = SKILL_DIR / "references" / "tool-stacks.md"
FIXTURES = (
    REPO_ROOT / "tests" / "skills" / "fixtures" / "contract_testing" / "rest-diff"
)
DIFF_TIMEOUT_SECONDS = 120

BASELINE = "baseline.json"
ORDER = "#/components/schemas/Order"
NEW_ORDER = "#/components/schemas/NewOrder"
QUANTITY = f"{NEW_ORDER}/properties/quantity"
GET_ORDER = "#/paths/~1orders~1{id}/get"

# Each breaking fixture: the one class it breaks, the location of the finding,
# and the name of the changed thing.
BREAKING = {
    "removes-a-response-field.json": ("field-removed", ORDER, "sku"),
    "removes-an-optional-response-field.json": ("field-removed", ORDER, "note"),
    "removes-a-request-field.json": ("field-removed", NEW_ORDER, "reference"),
    "removes-an-operation.json": (
        "operation-removed",
        "#/paths/~1orders~1{id}/delete",
        "DELETE /orders/{id}",
    ),
    "removes-a-parameter.json": ("parameter-removed", GET_ORDER, "expand"),
    "removes-a-status-code.json": (
        "status-code-removed",
        f"{GET_ORDER}/responses",
        "404",
    ),
    "removes-a-response-enum-value.json": (
        "response-enum-value-removed",
        f"{ORDER}/properties/status",
        "cancelled",
    ),
    "narrows-a-type.json": ("type-changed", QUANTITY, "quantity"),
    "narrows-to-a-lower-maximum.json": ("maximum-lowered", QUANTITY, "quantity"),
    "narrows-to-a-higher-minimum.json": ("minimum-raised", QUANTITY, "quantity"),
    "makes-an-optional-field-required.json": (
        "optional-field-made-required",
        NEW_ORDER,
        "giftMessage",
    ),
    "adds-a-required-request-field.json": (
        "required-field-added",
        NEW_ORDER,
        "currency",
    ),
}
ADDITIVE_FIXTURE = "adds-an-optional-field.json"
ADDED_FIELD = "trackingUrl"

# The rows of the scenario outline, and the fixtures that stand for each row.
OUTLINE_ROWS = {
    "removes a field": [
        "removes-a-response-field.json",
        "removes-an-optional-response-field.json",
        "removes-a-request-field.json",
    ],
    "removes an operation": ["removes-an-operation.json"],
    "removes a parameter": ["removes-a-parameter.json"],
    "removes a status code": ["removes-a-status-code.json"],
    "removes a response enum value": ["removes-a-response-enum-value.json"],
    "narrows a type": [
        "narrows-a-type.json",
        "narrows-to-a-lower-maximum.json",
        "narrows-to-a-higher-minimum.json",
        "makes-an-optional-field-required.json",
    ],
    "adds a required request field": ["adds-a-required-request-field.json"],
}


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_every_outline_row_is_backed_by_fixtures_and_every_fixture_by_a_row():
    rows = [name for names in OUTLINE_ROWS.values() for name in names]
    assert sorted(rows) == sorted(BREAKING)


# An oracle that does not share code with the evaluator: the full message.
LITERAL_MESSAGES = {
    "removes-an-operation.json": (
        "operation-removed #/paths/~1orders~1{id}/delete "
        "Operation `DELETE /orders/{id}` was removed. "
        "Fix: restore DELETE /orders/{id}, or publish the removal as a new API version."
    ),
    "narrows-to-a-lower-maximum.json": (
        "maximum-lowered #/components/schemas/NewOrder/properties/quantity "
        "Maximum of `quantity` was lowered from 1000 to 500. "
        "Fix: restore the previous maximum of quantity."
    ),
    "adds-a-required-request-field.json": (
        "required-field-added #/components/schemas/NewOrder "
        "Required request field `currency` was added. "
        "Fix: remove currency from the required list."
    ),
}


# The documented classes and hints.

DOC_TEXT = DIFF_DOC.read_text(encoding="utf-8")
FENCE = re.compile(r'^```(\w+) title="([^"]+)"\n(.*?)^```$', re.MULTILINE | re.DOTALL)


def documented_classes() -> dict[str, str]:
    """Each documented class and its fix hint. The additive class has no hint."""
    rows = [
        *table_rows(h2_section(DOC_TEXT, "Breaking changes")),
        *table_rows(h2_section(DOC_TEXT, "Narrowed types")),
        *table_rows(h2_section(DOC_TEXT, "Additive changes")),
    ]
    return {row["Class"].strip("`"): row.get("Fix hint", "").strip("`") for row in rows}


# The documented commands and the tool-stacks table.


def suggested_diff_tools() -> dict[str, tuple[str, str]]:
    """Each stack key to the suggested diff tool and its pin."""
    text = TOOL_STACKS.read_text(encoding="utf-8")
    found = {}
    for key in ("spring-boot", "node", "dotnet", "cli"):
        for row in table_rows(h2_section(text, key)):
            if (
                row["Test type"] == "Breaking-change diff"
                and row["Role"] == "suggested"
            ):
                found[key] = (row["Tool"], row["Pin"])
    return found


def documented_commands() -> dict[str, str]:
    return {
        row["Stack"].strip("`"): row["Command"].strip("`")
        for row in table_rows(h2_section(DOC_TEXT, "Commands"))
    }


def test_each_stack_command_runs_the_tool_that_tool_stacks_suggests_at_its_pin():
    commands = documented_commands()
    tools = suggested_diff_tools()
    assert commands.keys() == tools.keys()
    for stack, (tool, _pin) in tools.items():
        assert tool == "oasdiff", stack
        assert tool in commands[stack], stack
        assert ("<pin>" in commands[stack]) == (stack != "node"), stack


def test_each_command_takes_the_baseline_and_the_spec_as_placeholders():
    for stack, command in documented_commands().items():
        assert "<baseline-spec>" in command, stack
        assert "<spec>" in command, stack
        assert command.index("<baseline-spec>") < command.index("<spec>"), stack


def severity_rows() -> list[dict[str, str]]:
    """The rows of the table under the `### Severity configuration` heading."""
    section = section_outside_code(
        DOC_TEXT, r"^### Severity configuration for oasdiff$", r"^#{2,3} "
    )
    return table_rows(section)


def severity_file() -> str:
    files = {title: body for _lang, title, body in FENCE.findall(DOC_TEXT)}
    return files["oasdiff-severity-levels.txt"]


def test_the_severity_file_raises_each_check_it_names_to_err():
    lines = [line.split() for line in severity_file().splitlines() if line.strip()]
    assert lines
    assert all(len(line) == 2 and line[1] == "err" for line in lines)
    documented = {row["`oasdiff` check"].strip("`") for row in severity_rows()}
    assert documented == {line[0] for line in lines}


# The severity file is what makes these classes fail: without it, the tool's
# default levels let them pass.
NEEDS_SEVERITY_FILE = [
    "removes-a-parameter.json",
    "removes-a-request-field.json",
    "removes-an-optional-response-field.json",
    "removes-a-response-enum-value.json",
    "removes-a-status-code.json",
]


def test_every_class_that_needs_the_severity_file_is_listed_in_the_documented_table():
    rows = severity_rows()
    assert len(rows) == len(severity_file().strip().splitlines())
    assert {BREAKING[f][0] for f in NEEDS_SEVERITY_FILE} == {
        re.sub(r"\s*\(.*\)", "", row["Class it gates"]).strip("`") for row in rows
    }
