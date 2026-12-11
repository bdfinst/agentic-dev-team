"""The REST consumer diff of the contract-testing skill.

`references/rest/diff-tests.md` defines the consumer diff: the consumer's pinned
spec against the latest spec, filtered by the client's call list. These tests
check only that the documented commands take the pinned and latest spec and do
not fail on the tool's exit code.
"""

from __future__ import annotations

import re

from skill_doc_helpers import section_outside_code, table_rows
from test_contract_testing_diff import (
    DOC_TEXT,
)

# Independent oracles: the full message, written out, for two outcomes.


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
