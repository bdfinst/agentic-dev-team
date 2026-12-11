"""The REST provider conformance of the contract-testing skill.

`references/rest/provider-tests.md` defines four checks. The real conformance tool
runs them; these tests check only that the documented commands agree with the
tool-stacks table and take the spec and base URL as placeholders.
"""

from __future__ import annotations

from skill_doc_helpers import PLUGIN_ROOT, h2_section, table_rows

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
PROVIDER_DOC = SKILL_DIR / "references" / "rest" / "provider-tests.md"
TOOL_STACKS = SKILL_DIR / "references" / "tool-stacks.md"

# The rows of the scenario outline: the defect, the stub mode that has it, the one
# check that must fail, and what its message must name.


# --- fixtures and the stub -------------------------------------------------


# --- a seeded-bad provider fails exactly its check -------------------------


# An oracle that does not share code with the evaluator: the full first message.


# --- the extra-field request example ----------------------------------------


# --- a compliant provider passes -------------------------------------------


# --- the examples come from the spec file ----------------------------------


# --- each check can fail ---------------------------------------------------


# --- what a body must match -------------------------------------------------


# --- the documented checks, mutations, reports, and commands -----------------

DOC_TEXT = PROVIDER_DOC.read_text(encoding="utf-8")


def unquoted(row: dict[str, str]) -> dict[str, str]:
    return {key: value.strip("`") for key, value in row.items()}


def documented_commands() -> dict[str, str]:
    return {
        row["Stack"]: row["Command"]
        for row in map(unquoted, table_rows(h2_section(DOC_TEXT, "Commands")))
    }


def conformance_rows() -> dict[str, tuple[str, str]]:
    """Each stack key to the suggested conformance tool and its pin."""
    text = TOOL_STACKS.read_text(encoding="utf-8")
    found = {}
    for key in ("spring-boot", "node", "dotnet", "cli"):
        for row in table_rows(h2_section(text, key)):
            if (
                row["Test type"] == "Provider conformance"
                and row["Role"] == "suggested"
            ):
                found[key] = (row["Tool"], row["Pin"])
    return found


def test_each_stack_command_runs_the_tool_that_tool_stacks_suggests():
    commands = documented_commands()
    tools = conformance_rows()
    assert commands.keys() == tools.keys()
    for stack, (tool, pin) in tools.items():
        assert tool == "schemathesis"
        command = commands[stack].replace("<pin>", pin)
        assert command.startswith(
            "docker run" if stack == "cli" else "schemathesis run"
        )
        assert (f"schemathesis/schemathesis:{pin} run" in command) == (stack == "cli")


def test_each_command_takes_the_spec_and_the_base_url_as_placeholders_once():
    for stack, command in documented_commands().items():
        for placeholder in ("<spec>", "<base-url>"):
            assert command.count(placeholder) == 1, (stack, placeholder)


def test_each_command_sends_the_examples_only_and_keeps_the_cache_out_of_the_project():
    for stack, command in documented_commands().items():
        assert "--phases examples " in command, stack
        assert "--generation-database none" in command, stack
