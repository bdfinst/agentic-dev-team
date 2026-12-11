"""The REST consumer diff of the contract-testing skill.

`references/rest/diff-tests.md` defines the consumer diff: the consumer's pinned
spec against the latest spec, filtered by the client's call list. These tests
check only that the documented commands take the pinned and latest spec and do
not fail on the tool's exit code.
"""

from __future__ import annotations

import json
import re

from skill_doc_helpers import section_outside_code, table_rows
from test_contract_testing_diff import (
    DOC_TEXT,
    FIXTURES,
)

CONSUMER = FIXTURES / "consumer"
PINNED = "pinned.json"
DELETE_ORDER = "DELETE /orders/{id}"

OPERATION_REMOVED = "latest-removes-an-operation.json"
PATH_REMOVED = "latest-removes-a-path.json"
PARAMETER_REMOVED = "latest-removes-a-parameter.json"
CALLS_DELETE = "calls-delete-order.json"
CALLS_EXPAND = "calls-get-order-with-expand.json"
CALLS_NO_EXPAND = "calls-get-order-without-expand.json"


def load(name: str) -> dict | list:
    return json.loads((CONSUMER / name).read_text(encoding="utf-8"))


# Independent oracles: the full message, written out, for two outcomes.
USED_OPERATION_MESSAGE = (
    "operation-removed #/paths/~1orders~1{id}/delete "
    "Operation `DELETE /orders/{id}` was removed. "
    "Fix: stop calling DELETE /orders/{id}, or ask the provider to restore it."
)
USED_PARAMETER_MESSAGE = (
    "parameter-removed #/paths/~1orders~1{id}/get "
    "Parameter `expand` (query) was removed. "
    "Fix: stop sending expand, or ask the provider to restore it."
)


# The call list is what decides the verdict.


# The documented classes, hints, and command.

CONSUMER_SECTION = section_outside_code(DOC_TEXT, r"^## Consumer diff$", r"^## ")


def subsection(heading: str) -> str:
    return section_outside_code(
        CONSUMER_SECTION, rf"^### {re.escape(heading)}$", r"^#{2,3} "
    )


def documented_commands() -> dict[str, str]:
    return {
        row["Stack"].strip("`"): row["Command"].strip("`")
        for row in table_rows(subsection("Consumer commands"))
    }


def test_each_consumer_command_takes_the_pinned_and_the_latest_spec_as_placeholders():
    commands = documented_commands()
    assert commands
    for stack, command in commands.items():
        assert "oasdiff" in command, stack
        assert "--severity-levels oasdiff-severity-levels.txt" in command, stack
        assert command.index("<pinned-spec>") < command.index("<latest-spec>"), stack


def test_no_consumer_command_fails_on_the_tool_exit_code():
    for stack, command in documented_commands().items():
        assert "--fail-on" not in command, stack
