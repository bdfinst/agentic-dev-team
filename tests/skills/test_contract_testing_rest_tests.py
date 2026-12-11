"""The REST provider conformance of the contract-testing skill.

`references/rest/provider-tests.md` defines four checks. The real conformance tool
runs them; these tests check only that the documented commands agree with the
tool-stacks table and take the spec and base URL as placeholders.
"""

from __future__ import annotations

import json
import re

from skill_doc_helpers import PLUGIN_ROOT, REPO_ROOT, h2_section, table_rows

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
PROVIDER_DOC = SKILL_DIR / "references" / "rest" / "provider-tests.md"
TOOL_STACKS = SKILL_DIR / "references" / "tool-stacks.md"
FIXTURES = (
    REPO_ROOT
    / "tests"
    / "skills"
    / "fixtures"
    / "contract_testing"
    / "rest-conformance"
)
SPEC = "orders.json"
TOOL_TIMEOUT_SECONDS = 180
EXCEPTION_KEY = "x-contract-testing-reject-unknown-fields"

# The rows of the scenario outline: the defect, the stub mode that has it, the one
# check that must fail, and what its message must name.


def load_spec() -> dict:
    return json.loads((FIXTURES / SPEC).read_text(encoding="utf-8"))


def spec_with(change) -> dict:
    doc = load_spec()
    change(doc)
    return doc


def new_order_schema(doc: dict) -> dict:
    return doc["components"]["schemas"]["NewOrder"]


def post_examples(doc: dict) -> dict:
    media = doc["paths"]["/orders"]["post"]["requestBody"]["content"][
        "application/json"
    ]
    return media["examples"]


# --- fixtures and the stub -------------------------------------------------


# --- a seeded-bad provider fails exactly its check -------------------------


# An oracle that does not share code with the evaluator: the full first message.


# --- the extra-field request example ----------------------------------------


# --- a compliant provider passes -------------------------------------------


# --- the examples come from the spec file ----------------------------------


# --- each check can fail ---------------------------------------------------


def never_fires(_exchange) -> list[str]:
    return []


def always_fires(_exchange) -> list[str]:
    return ["A problem."]


def sends_nothing(_doc):
    return iter(())


# --- what a body must match -------------------------------------------------

ORDER = {
    "type": "object",
    "additionalProperties": False,
    "required": ["id", "tags"],
    "properties": {
        "id": {"type": "string"},
        "note": {"type": "string", "nullable": True},
        "state": {"enum": ["open", "shut"]},
        "tags": {"type": "array", "items": {"type": "integer"}},
        "owner": {
            "type": "object",
            "required": ["name"],
            "additionalProperties": False,
            "properties": {"name": {"type": "string"}},
        },
    },
}


# --- the documented checks, mutations, reports, and commands -----------------

DOC_TEXT = PROVIDER_DOC.read_text(encoding="utf-8")


def unquoted(row: dict[str, str]) -> dict[str, str]:
    return {key: value.strip("`") for key, value in row.items()}


def documented_checks() -> dict[str, dict[str, str]]:
    return {
        row["Check"]: row
        for row in map(unquoted, table_rows(h2_section(DOC_TEXT, "Checks")))
    }


def documented_mutations() -> dict[str, dict[str, str]]:
    return {
        row["Mutation"]: row
        for row in map(unquoted, table_rows(h2_section(DOC_TEXT, "Mutations")))
    }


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


def text_blocks(name: str) -> list[list[str]]:
    """The `text` fenced blocks of the `## <name>` section of the doc, each as lines."""
    section = re.search(
        rf"^## {name}\n(.*?)(?=^## |\Z)", DOC_TEXT, re.DOTALL | re.MULTILINE
    )
    return [
        block.strip().splitlines()
        for block in re.findall(r"```text\n(.*?)```", section[1], re.DOTALL)
    ]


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
