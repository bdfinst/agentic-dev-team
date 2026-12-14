"""Structure of contract-testing/references/consumer-tests.md and
provider-tests.md: the per-stack setup table, the three assertions, the runner
and run-path tables (the runners are checked against contract-artifacts.md),
and the mutation tables. No test starts a container."""

from __future__ import annotations

import hashlib
import re
import sys

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    h2_section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from microcks_pin import PIN_KEYS

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
CONSUMER_FILE = SKILL_DIR / "references" / "consumer-tests.md"
PROVIDER_FILE = SKILL_DIR / "references" / "provider-tests.md"
ARTIFACTS_FILE = SKILL_DIR / "references" / "contract-artifacts.md"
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
# A runner id is an upper-case word with underscores, in a code span.
RUNNER_PATTERN = re.compile(r"`([A-Z][A-Z_]+)`")
# The run path a stack with no module takes, and the pin key of its image.
DRY_RUN_PATH = "Dry-run"
SERVER_RUN_PATH = "Server run"
PATH_IMAGES = {DRY_RUN_PATH: "uber-native", SERVER_RUN_PATH: "uber"}
# The one runner the dry-run path is known to run; every other runner uses the server run.
DRY_RUN_RUNNER = "OPEN_API_SCHEMA"
# Path words that mark a production or hand-written location.
PRODUCTION_PATH = re.compile(
    r"(?:\b(?:src|app|lib|main|pkg|cmd)/)|\bproduction\b|\bhand-written\b",
    re.IGNORECASE,
)


@pytest.fixture(scope="module")
def consumer_text() -> str:
    return CONSUMER_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def provider_text() -> str:
    return PROVIDER_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def artifacts_text() -> str:
    return ARTIFACTS_FILE.read_text(encoding="utf-8")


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


def row_problems(row: dict[str, str]) -> list[str]:
    """Why one mutation row is not a safe, restorable mutation. Empty when its
    target is a scratch copy outside production paths and its expected failing
    check and restore are filled in."""
    name = row["Mutation"]
    problems = []
    if SCRATCH_TARGET not in row["Target"].lower():
        problems.append(f"{name}: Target is not a scratch copy")
    if PRODUCTION_PATH.search(row["Target"]):
        problems.append(f"{name}: Target names a production path")
    for column in ("Expected failing check", "Restore"):
        if not row[column]:
            problems.append(f"{name}: empty {column}")
    return problems


def mutation_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the mutation rows break the consumer mutation contract. Empty when
    there are exactly two rows that pass `row_problems` and whose failing checks
    name two different assertions."""
    if len(rows) != 2:
        return [f"expected 2 mutation rows, got {len(rows)}"]
    problems = [problem for row in rows for problem in row_problems(row)]
    named = [
        [key for key in MUTATED_CHECKS if key in row["Expected failing check"].lower()]
        for row in rows
    ]
    if any(len(keys) != 1 for keys in named):
        problems.append(f"each failing check must name one assertion: {named}")
    elif named[0] == named[1]:
        problems.append(f"both rows name the {named[0][0]} check")
    return problems


def provider_mutation_rows(provider_text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(provider_text, "Mutation"))


def provider_mutation_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the provider mutation table breaks its contract. Empty when it holds
    exactly one row that passes `row_problems`."""
    if len(rows) != 1:
        return [f"expected 1 mutation row, got {len(rows)}"]
    return row_problems(rows[0])


def runner_ids(cell: str) -> list[str]:
    """The runner ids a table cell names, in order."""
    return RUNNER_PATTERN.findall(cell)


def runner_problems(
    provider_rows: list[dict[str, str]], api_rows: list[dict[str, str]]
) -> list[str]:
    """Why the provider runner table does not cover the API types table's
    runners. Empty when each table lists the same runner set, with no runner
    twice in the provider table, every provider row names exactly one runner
    and its target, and the API types table lists a runner at all."""
    expected = {r for row in api_rows for r in runner_ids(row["Runner"])}
    listed = [r for row in provider_rows for r in runner_ids(row["Runner"])]
    problems = [] if expected else ["the API types table lists no runner"]
    problems += [
        f"{row['Runner']}: expected one runner per row"
        for row in provider_rows
        if len(runner_ids(row["Runner"])) != 1
    ]
    if set(listed) != expected:
        problems.append(
            f"missing {sorted(expected - set(listed))}, extra {sorted(set(listed) - expected)}"
        )
    if len(listed) != len(set(listed)):
        problems.append(f"runner listed twice in {listed}")
    problems += [
        f"{row['Runner']}: empty Target" for row in provider_rows if not row["Target"]
    ]
    return problems


def run_path_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the run-path table does not map each path to its pin key. Empty when
    the rows are the dry-run and server-run paths, in that order, each with the
    image key that path needs and a non-empty Applies when, and the dry-run row
    names only the one runner that a dry-run is known to run."""
    paths = [row["Path"] for row in rows]
    if paths != list(PATH_IMAGES):
        return [f"paths {paths} differ from {list(PATH_IMAGES)}"]
    problems = []
    for row in rows:
        image = row["Image from the pin block"].strip("`")
        if image not in PIN_KEYS:
            problems.append(f"{row['Path']}: {image!r} is not a pin key")
        elif image != PATH_IMAGES[row["Path"]]:
            problems.append(
                f"{row['Path']}: image {image!r}, expected {PATH_IMAGES[row['Path']]!r}"
            )
        if not row["Applies when"]:
            problems.append(f"{row['Path']}: empty Applies when")
    dry_run_runners = runner_ids(rows[0]["Applies when"])
    if dry_run_runners != [DRY_RUN_RUNNER]:
        problems.append(
            f"Dry-run names runners {dry_run_runners}, expected only {DRY_RUN_RUNNER}"
        )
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


API_ROWS = [
    {"API": "REST", "Runner": "`OPEN_API_SCHEMA`"},
    {
        "API": "SOAP",
        "Runner": "`SOAP_UI` for a project with assertions; `SOAP_HTTP` for a WSDL",
    },
]


def provider_row(runner: str, target: str = "t") -> dict[str, str]:
    return {"Runner": runner, "Target": target}


def runners_in_sentence_naming(text: str, phrase: str) -> list[str]:
    """The runner ids in the first sentence of `text` that holds `phrase`."""
    sentence = next(s for s in re.split(r"(?<=\.)\s+", text) if phrase in s)
    return runner_ids(sentence)


def test_no_shipped_file_points_a_container_at_host_docker_internal():
    uses = [
        f"{path.name}: {line}"
        for path in sorted(SKILL_DIR.rglob("*.md"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if "host.docker.internal" in line and "Never use" not in line
    ]
    assert uses == []


# contract-pin: schema-field: SOAP runner selection sentences
def test_provider_tests_pick_the_soap_runner_from_the_artifact(provider_text):
    text = " ".join(provider_text.split())
    assert runners_in_sentence_naming(text, "carries assertions") == ["SOAP_UI"]
    assert runners_in_sentence_naming(text, "A WSDL, or") == ["SOAP_HTTP"]


def test_provider_runners_equal_the_api_types_runners(provider_text, artifacts_text):
    provider_rows = table_rows(h2_section(provider_text, "Runners"))
    api_rows = table_rows(h2_section(artifacts_text, "API types"))
    assert runner_problems(provider_rows, api_rows) == []


@pytest.mark.parametrize(
    ("provider_rows", "expected"),
    [
        (
            [provider_row("`OPEN_API_SCHEMA`"), provider_row("`SOAP_HTTP`")],
            ["missing ['SOAP_UI'], extra []"],
        ),
        (
            [
                provider_row("`OPEN_API_SCHEMA`"),
                provider_row("`SOAP_HTTP`"),
                provider_row("`SOAP_UI`"),
                provider_row("`GRPC_PROTOBUF`"),
            ],
            ["missing [], extra ['GRPC_PROTOBUF']"],
        ),
        (
            [
                provider_row("`OPEN_API_SCHEMA`"),
                provider_row("`SOAP_HTTP`"),
                provider_row("`SOAP_UI`"),
                provider_row("`SOAP_UI`"),
            ],
            [
                "runner listed twice in ['OPEN_API_SCHEMA', 'SOAP_HTTP', 'SOAP_UI', 'SOAP_UI']"
            ],
        ),
        (
            [
                provider_row("`OPEN_API_SCHEMA`", ""),
                provider_row("`SOAP_HTTP`"),
                provider_row("`SOAP_UI`"),
            ],
            ["`OPEN_API_SCHEMA`: empty Target"],
        ),
        (
            [
                provider_row("`OPEN_API_SCHEMA`"),
                provider_row("`SOAP_HTTP` or `SOAP_UI`"),
            ],
            ["`SOAP_HTTP` or `SOAP_UI`: expected one runner per row"],
        ),
        (
            [
                provider_row("`OPEN_API_SCHEMA`"),
                provider_row("`SOAP_HTTP`"),
                provider_row("`SOAP_UI`"),
            ],
            [],
        ),
    ],
)
def test_runner_check_flags_a_missing_extra_repeated_or_targetless_runner(
    provider_rows, expected
):
    assert runner_problems(provider_rows, API_ROWS) == expected


def run_path_row(path: str, image: str, applies: str = "x") -> dict[str, str]:
    return {"Path": path, "Applies when": applies, "Image from the pin block": image}


def dry_run_row(
    image: str = "`uber-native`", applies: str = "The `OPEN_API_SCHEMA` runner."
) -> dict[str, str]:
    return run_path_row("Dry-run", image, applies)


# contract-pin: schema-field: run-path table paths and their pin keys
def test_run_path_table_maps_dry_run_to_the_native_image_and_server_run_to_uber(
    provider_text,
):
    rows = table_rows(h2_section(provider_text, "Run path"))
    assert run_path_problems(rows) == []


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([dry_run_row(), run_path_row("Server run", "`uber`")], []),
        (
            [run_path_row("Server run", "`uber`"), dry_run_row()],
            ["paths ['Server run', 'Dry-run'] differ from ['Dry-run', 'Server run']"],
        ),
        (
            [dry_run_row("`uber`"), run_path_row("Server run", "`uber`")],
            ["Dry-run: image 'uber', expected 'uber-native'"],
        ),
        (
            [dry_run_row(), run_path_row("Server run", "`latest`")],
            ["Server run: 'latest' is not a pin key"],
        ),
        (
            [dry_run_row(applies=""), run_path_row("Server run", "`uber`")],
            [
                "Dry-run: empty Applies when",
                "Dry-run names runners [], expected only OPEN_API_SCHEMA",
            ],
        ),
        (
            [
                dry_run_row(applies="`OPEN_API_SCHEMA` or `ASYNC_API_SCHEMA`."),
                run_path_row("Server run", "`uber`"),
            ],
            [
                (
                    "Dry-run names runners ['OPEN_API_SCHEMA', 'ASYNC_API_SCHEMA'], "
                    "expected only OPEN_API_SCHEMA"
                )
            ],
        ),
    ],
)
def test_run_path_check_flags_a_wrong_order_image_or_empty_condition(rows, expected):
    assert run_path_problems(rows) == expected


# contract-pin: schema-field: provider mutation table columns
def test_provider_mutation_table_has_the_planned_columns(provider_text):
    rows = provider_mutation_rows(provider_text)
    assert rows
    assert list(rows[0]) == MUTATION_COLUMNS


def test_provider_mutation_table_holds_one_scratch_copy_mutation(provider_text):
    assert provider_mutation_problems(provider_mutation_rows(provider_text)) == []


PROVIDER_ROW = {
    "Mutation": "m",
    "Target": "A scratch copy of the contract artifact.",
    "Expected failing check": "The runner's schema check.",
    "Restore": "Delete the scratch copy.",
}


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([PROVIDER_ROW], []),
        ([], ["expected 1 mutation row, got 0"]),
        ([PROVIDER_ROW, PROVIDER_ROW], ["expected 1 mutation row, got 2"]),
        (
            [{**PROVIDER_ROW, "Target": "The contract artifact."}],
            ["m: Target is not a scratch copy"],
        ),
    ],
)
def test_provider_mutation_check_flags_a_row_count_or_a_row_that_breaks_the_contract(
    rows, expected
):
    assert provider_mutation_problems(rows) == expected


# The Microcks consumer rules stay as they are while the REST consumer rules live in
# `references/rest/consumer-tests.md`. The oracle is a pinned digest, not `git show`:
# once the change is committed, HEAD holds the new text and a comparison with HEAD
# cannot fail, and a shallow CI clone has no earlier commit to compare with. Change
# the digest only with a deliberate edit of the Microcks rules.
MICROCKS_CONSUMER_TESTS_SHA256 = (
    "0fc5d35c21e41110ae0ebb9cbf188cb15bf7d4ebae6b656d6ea470f565f459e8"
)


def is_microcks_consumer_rules(data: bytes) -> bool:
    return hashlib.sha256(data).hexdigest() == MICROCKS_CONSUMER_TESTS_SHA256


def test_the_microcks_consumer_rules_are_byte_unchanged():
    assert is_microcks_consumer_rules(CONSUMER_FILE.read_bytes())


def test_the_unchanged_check_fails_when_one_byte_of_the_microcks_rules_changes():
    changed = bytearray(CONSUMER_FILE.read_bytes())
    changed[0] ^= 1
    assert not is_microcks_consumer_rules(bytes(changed))
