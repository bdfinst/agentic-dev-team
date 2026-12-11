"""The REST provider diff of the contract-testing skill.

`references/rest/diff-tests.md` defines each breaking class and holds the severity
file that the skill writes to the user's repo. The real diff tool decides what
breaks; these tests check only that the documented classes, severity file, and
per-stack commands agree with the tool-stacks table.
"""

from __future__ import annotations

import re

from skill_doc_helpers import (
    PLUGIN_ROOT,
    h2_section,
    section_outside_code,
    table_rows,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
DIFF_DOC = SKILL_DIR / "references" / "rest" / "diff-tests.md"
TOOL_STACKS = SKILL_DIR / "references" / "tool-stacks.md"


DOC_TEXT = DIFF_DOC.read_text(encoding="utf-8")
FENCE = re.compile(r'^```(\w+) title="([^"]+)"\n(.*?)^```$', re.MULTILINE | re.DOTALL)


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


# The classes that the tool's default levels let pass, so the severity file
# must raise them.
NEEDS_SEVERITY_FILE = {
    "field-removed",
    "parameter-removed",
    "response-enum-value-removed",
    "status-code-removed",
}


def test_every_class_that_needs_the_severity_file_is_listed_in_the_documented_table():
    rows = severity_rows()
    assert len(rows) == len(severity_file().strip().splitlines())
    assert NEEDS_SEVERITY_FILE == {
        re.sub(r"\s*\(.*\)", "", row["Class it gates"]).strip("`") for row in rows
    }
