"""The REST provider fuzzing of the contract-testing skill.

`references/rest/fuzz-tests.md` defines three checks. The real fuzz tool runs
them; these tests check only that the documented commands agree with the
tool-stacks table, take the spec, base URL and seed as placeholders, and pass
the seed once.
"""

from __future__ import annotations

import json

from skill_doc_helpers import PLUGIN_ROOT, REPO_ROOT, h2_section, table_rows

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
FUZZ_DOC = SKILL_DIR / "references" / "rest" / "fuzz-tests.md"
TOOL_STACKS = SKILL_DIR / "references" / "tool-stacks.md"
FIXTURES = (
    REPO_ROOT / "tests" / "skills" / "fixtures" / "contract_testing" / "rest-fuzz"
)
SECURED_SPEC = "orders.json"
OPEN_SPEC = "orders-open.json"
SEED = 42
OTHER_SEED = 43
FUZZ_TIMEOUT_SECONDS = 180

# The rows of the scenario outline: the defect, the stub mode that has it, and
# the one check that must fail.


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# --- fixtures and the stub -------------------------------------------------


# --- a seeded-bad provider fails exactly its check -----------------------


# An oracle that does not share code with the evaluator: the full message. The
# valid values around the bound under test come from the seed, so they are patterns.
SKU_VALUE = r"[a-z]{2,19}"
QUANTITY_VALUE = r"(?:[2-9]|[1-9][0-9])"


# --- a compliant provider passes -----------------------------------------


# --- a spec with no secured operation skips the credential check ---------


# --- the requests that each check sends ------------------------------------


# --- each check can fail ---------------------------------------------------


def never_fires(_probe, _status) -> bool:
    return False


def always_fires(_probe, _status) -> bool:
    return True


def sends_nothing(_doc, _headers, _rng):
    return iter(())


# --- one seed gives one set of requests ------------------------------------


# --- the documented checks, kinds, and commands ----------------------------

DOC_TEXT = FUZZ_DOC.read_text(encoding="utf-8")


def documented_checks() -> dict[str, dict[str, str]]:
    return {
        row["Check"].strip("`"): {key: value.strip("`") for key, value in row.items()}
        for row in table_rows(h2_section(DOC_TEXT, "Checks"))
    }


def documented_kinds() -> set[str]:
    return {
        row["Kind"].strip("`")
        for row in table_rows(h2_section(DOC_TEXT, "Malformed requests"))
    }


def fuzzing_rows() -> dict[str, tuple[str, str]]:
    """Each stack key to the suggested fuzzing tool and its pin."""
    text = TOOL_STACKS.read_text(encoding="utf-8")
    found = {}
    for key in ("spring-boot", "node", "dotnet", "cli"):
        for row in table_rows(h2_section(text, key)):
            if row["Test type"] == "Provider fuzzing" and row["Role"] == "suggested":
                found[key] = (row["Tool"], row["Pin"])
    return found


def documented_commands() -> dict[str, str]:
    return {
        row["Stack"].strip("`"): row["Command"].strip("`")
        for row in table_rows(h2_section(DOC_TEXT, "Commands"))
    }


def test_each_stack_command_runs_the_tool_that_tool_stacks_suggests():
    commands = documented_commands()
    tools = fuzzing_rows()
    assert commands.keys() == tools.keys()
    for stack, (tool, pin) in tools.items():
        assert tool == "schemathesis"
        command = commands[stack].replace("<pin>", pin)
        expected = "docker run" if stack == "cli" else "schemathesis run"
        assert command.startswith(expected), stack
        assert (f"schemathesis/schemathesis:{pin} run" in command) == (
            stack == "cli"
        ), stack


def test_each_command_takes_the_spec_the_base_url_and_the_seed_as_placeholders():
    for stack, command in documented_commands().items():
        for placeholder in ("<spec>", "<base-url>", "<seed>"):
            assert command.count(placeholder) == 1, (stack, placeholder)


def test_each_command_passes_the_seed_once_and_derandomizes_without_the_deterministic_mode():
    for stack, command in documented_commands().items():
        assert command.count("--seed <seed>") == 1, stack
        assert command.count("--seed") == 1, stack
        assert "--generation-database none" in command, stack
        assert "--generation-deterministic" not in command, stack
