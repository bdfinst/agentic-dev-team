"""The REST provider diff of the contract-testing skill.

`references/rest/diff-tests.md` defines each breaking class and holds the severity
file that the skill writes to the user's repo. These tests show that:

- a reference evaluator fails each seeded-bad spec on exactly its own class, and
  its message names the changed field, operation, parameter, status code, or
  enum value;
- an additive change passes, and the report names the added field as additive;
- each class's check can fail: a check broken to never fire, to always fire, or
  to leave out the name makes the matching test fail;
- the documented classes, hints, and commands match the evaluator and the
  tool-stacks table; and
- the documented command, run by the real diff tool, passes and fails the same
  fixtures as the evaluator and names the same items.

The real-tool test skips when the tool is absent and `CI` is unset. With `CI` set
and the tool absent, it fails.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from contract_testing_diff_evaluator import (
    ADDITIVE_CLASS,
    BREAKING_CLASSES,
    Change,
    evaluate,
    report,
)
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


def failing(results: dict[str, list[Change]]) -> dict[str, list[tuple[str, str]]]:
    return {
        klass: [(c.location, c.name) for c in changes]
        for klass, changes in results.items()
        if changes
    }


def assert_seeded_bad_spec_fails_only_its_class(fixture: str, classes) -> None:
    klass, location, name = BREAKING[fixture]
    results = evaluate(load(BASELINE), load(fixture), classes)
    assert failing(results) == {klass: [(location, name)]}
    message = results[klass][0].render()
    assert "\n" not in message
    assert message.count("Fix:") == 1
    assert f"`{name}`" in message


def assert_unchanged_spec_passes(classes) -> None:
    results = evaluate(load(BASELINE), load(BASELINE), classes)
    assert results.keys() == classes.keys()
    assert failing(results) == {}


def test_every_fixture_is_the_baseline_a_breaking_fixture_or_the_additive_one():
    on_disk = {path.name for path in FIXTURES.glob("*.json")}
    assert on_disk == {BASELINE, ADDITIVE_FIXTURE, *BREAKING}


def test_every_outline_row_is_backed_by_fixtures_and_every_fixture_by_a_row():
    rows = [name for names in OUTLINE_ROWS.values() for name in names]
    assert sorted(rows) == sorted(BREAKING)


def test_every_breaking_class_has_a_seeded_bad_fixture():
    assert {klass for klass, _, _ in BREAKING.values()} == set(BREAKING_CLASSES)


def test_an_unchanged_spec_passes_every_class():
    assert_unchanged_spec_passes(BREAKING_CLASSES)


@pytest.mark.parametrize("fixture", BREAKING)
def test_each_seeded_bad_spec_fails_exactly_its_class_and_names_the_change(fixture):
    assert_seeded_bad_spec_fails_only_its_class(fixture, BREAKING_CLASSES)


@pytest.mark.parametrize("fixture", BREAKING)
def test_the_provider_diff_fails_on_each_seeded_bad_spec(fixture):
    assert not report(load(BASELINE), load(fixture)).passes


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


@pytest.mark.parametrize("fixture", LITERAL_MESSAGES)
def test_a_failure_reads_exactly_as_the_literal_oracle_says(fixture):
    assert report(load(BASELINE), load(fixture)).lines() == [LITERAL_MESSAGES[fixture]]


def test_an_additive_change_passes_and_the_report_names_the_field_as_additive():
    result = report(load(BASELINE), load(ADDITIVE_FIXTURE))
    assert result.passes
    assert result.breaking == []
    assert result.lines() == [
        f"additive {ORDER} Optional field `{ADDED_FIELD}` was added."
    ]


def test_an_unchanged_spec_reports_nothing():
    assert report(load(BASELINE), load(BASELINE)).lines() == []


def test_a_field_added_as_required_is_breaking_and_not_additive():
    result = report(load(BASELINE), load("adds-a-required-request-field.json"))
    assert not result.passes
    assert result.additive == []


def test_a_response_that_tightens_its_own_range_passes():
    spec = load(BASELINE)
    spec["components"]["schemas"]["Order"]["properties"]["quantity"].update(
        {"minimum": 1, "maximum": 10}
    )
    baseline = load(BASELINE)
    baseline["components"]["schemas"]["Order"]["properties"]["quantity"].update(
        {"minimum": 0, "maximum": 100}
    )
    assert report(baseline, spec).passes


def test_a_response_field_that_becomes_required_passes():
    spec = load(BASELINE)
    spec["components"]["schemas"]["Order"]["required"].append("note")
    assert report(load(BASELINE), spec).passes


def test_a_removed_path_removes_each_of_its_operations():
    spec = load(BASELINE)
    del spec["paths"]["/orders/{id}"]
    removed = evaluate(load(BASELINE), spec)["operation-removed"]
    assert sorted(c.name for c in removed) == [
        "DELETE /orders/{id}",
        "GET /orders/{id}",
    ]


def never_fires(_baseline: dict, _spec: dict) -> list[Change]:
    return []


def always_fires(_baseline: dict, _spec: dict) -> list[Change]:
    return [Change("mutant", "#/", "mutant", "Mutant.", "Mutant.")]


def leaves_out_the_name(check):
    def mutant(baseline: dict, spec: dict) -> list[Change]:
        return [
            c._replace(name="", problem="Something changed.")
            for c in check(baseline, spec)
        ]

    return mutant


@pytest.mark.parametrize("fixture", BREAKING)
def test_a_check_that_never_fires_fails_its_seeded_bad_test(fixture):
    klass = BREAKING[fixture][0]
    mutant = {**BREAKING_CLASSES, klass: never_fires}
    with pytest.raises(AssertionError):
        assert_seeded_bad_spec_fails_only_its_class(fixture, mutant)


@pytest.mark.parametrize("klass", BREAKING_CLASSES)
def test_a_check_that_always_fires_fails_the_unchanged_spec_test(klass):
    mutant = {**BREAKING_CLASSES, klass: always_fires}
    with pytest.raises(AssertionError):
        assert_unchanged_spec_passes(mutant)


@pytest.mark.parametrize("fixture", BREAKING)
def test_a_check_that_fires_on_another_classes_fixture_fails_that_test(fixture):
    klass = BREAKING[fixture][0]
    other = next(name for name in BREAKING_CLASSES if name != klass)
    mutant = {**BREAKING_CLASSES, other: always_fires}
    with pytest.raises(AssertionError):
        assert_seeded_bad_spec_fails_only_its_class(fixture, mutant)


@pytest.mark.parametrize("fixture", BREAKING)
def test_a_check_whose_message_omits_the_name_fails_its_seeded_bad_test(fixture):
    klass = BREAKING[fixture][0]
    mutant = {**BREAKING_CLASSES, klass: leaves_out_the_name(BREAKING_CLASSES[klass])}
    with pytest.raises(AssertionError):
        assert_seeded_bad_spec_fails_only_its_class(fixture, mutant)


def test_a_diff_that_reports_the_added_field_as_breaking_fails_the_additive_test():
    mutant = {**BREAKING_CLASSES, "field-removed": always_fires}
    result = report(load(BASELINE), load(ADDITIVE_FIXTURE), mutant)
    assert not result.passes


def test_a_diff_that_drops_the_added_field_from_the_report_fails_the_additive_test():
    result = report(load(BASELINE), load(ADDITIVE_FIXTURE), additive=never_fires)
    assert result.lines() != [
        f"additive {ORDER} Optional field `{ADDED_FIELD}` was added."
    ]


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


def test_the_documented_classes_and_the_evaluator_name_the_same_classes():
    assert set(documented_classes()) == {*BREAKING_CLASSES, ADDITIVE_CLASS}


def test_each_documented_fix_hint_is_the_one_the_evaluator_reports():
    hints = documented_classes()
    for fixture, (klass, _location, name) in BREAKING.items():
        (change,) = evaluate(load(BASELINE), load(fixture))[klass]
        assert change.hint == hints[klass].replace("<name>", name)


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
        executable = {"LimeFlight.OpenAPI.Diff.CLI": "openapi-diff"}.get(tool, tool)
        assert executable in commands[stack], stack
        assert ("<pin>" in commands[stack]) == (stack in ("spring-boot", "cli")), stack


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


# The documented command, run by the real tool.


def find_oasdiff() -> str | None:
    return shutil.which("oasdiff")


@pytest.fixture(scope="module")
def oasdiff() -> str:
    binary = find_oasdiff()
    if binary is None:
        if os.environ.get("CI"):
            pytest.fail("oasdiff is not installed, and CI requires it")
        pytest.skip("oasdiff is not installed")
    return binary


@pytest.fixture(scope="module")
def severity_path(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("rest-diff-severity") / "oasdiff-severity-levels.txt"
    path.write_text(severity_file(), encoding="utf-8")
    return path


def run_oasdiff(
    oasdiff: str, command: str, fixture: str, severity: Path | None
) -> tuple[int, list[dict]]:
    """The exit code and the entries of `oasdiff <command>` for the baseline and
    `fixture`, in the form the documented command takes."""
    args = [oasdiff, command, str(FIXTURES / BASELINE), str(FIXTURES / fixture)]
    if severity is not None:
        args += ["--severity-levels", str(severity)]
    if command == "breaking":
        args += ["--fail-on", "ERR"]
    result = subprocess.run(
        [*args, "-f", "json"],
        capture_output=True,
        text=True,
        check=False,
        timeout=DIFF_TIMEOUT_SECONDS,
    )
    assert result.returncode in (0, 1), result.stderr
    return result.returncode, json.loads(result.stdout or "[]")


def candidate_names(entry: dict) -> set[str]:
    """What an `oasdiff` entry names: each backticked token in its message, and
    the operation it sits on."""
    return {
        *re.findall(r"`([^`]+)`", entry["text"]),
        f"{entry['operation']} {entry['path']}",
    }


def assert_same_items(names: set[str], entries: list[dict]) -> None:
    """Each evaluator name appears in an entry, and each entry holds a name."""
    assert all(any(n in candidate_names(e) for e in entries) for n in names), (
        names,
        entries,
    )
    assert all(names & candidate_names(e) for e in entries), (names, entries)


def evaluator_names(changes: list[Change]) -> set[str]:
    return {c.name for c in changes}


@pytest.mark.parametrize("fixture", BREAKING)
def test_the_documented_oasdiff_command_fails_and_names_what_the_evaluator_names(
    oasdiff, severity_path, fixture
):
    code, entries = run_oasdiff(oasdiff, "breaking", fixture, severity_path)
    result = report(load(BASELINE), load(fixture))
    assert code == 1
    assert not result.passes
    assert_same_items(evaluator_names(result.breaking), entries)


def test_the_documented_oasdiff_command_passes_an_additive_change(
    oasdiff, severity_path
):
    code, entries = run_oasdiff(oasdiff, "breaking", ADDITIVE_FIXTURE, severity_path)
    assert (code, entries) == (0, [])


def test_the_documented_oasdiff_report_names_the_added_field_at_level_info(
    oasdiff, severity_path
):
    _code, entries = run_oasdiff(oasdiff, "changelog", ADDITIVE_FIXTURE, severity_path)
    info = [e for e in entries if e["level"] == 1]
    result = report(load(BASELINE), load(ADDITIVE_FIXTURE))
    assert info == entries
    assert_same_items(evaluator_names(result.additive), info)


def test_the_documented_oasdiff_command_passes_an_unchanged_spec(
    oasdiff, severity_path
):
    result = subprocess.run(
        [
            oasdiff,
            "breaking",
            str(FIXTURES / BASELINE),
            str(FIXTURES / BASELINE),
            "--severity-levels",
            str(severity_path),
            "--fail-on",
            "ERR",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=DIFF_TIMEOUT_SECONDS,
    )
    assert result.returncode == 0


# The severity file is what makes these classes fail: without it, the tool's
# default levels let them pass.
NEEDS_SEVERITY_FILE = [
    "removes-a-parameter.json",
    "removes-a-request-field.json",
    "removes-an-optional-response-field.json",
    "removes-a-response-enum-value.json",
    "removes-a-status-code.json",
]


@pytest.mark.parametrize("fixture", NEEDS_SEVERITY_FILE)
def test_oasdiff_without_the_severity_file_passes_the_class_the_file_exists_for(
    oasdiff, fixture
):
    code, _entries = run_oasdiff(oasdiff, "breaking", fixture, None)
    assert code == 0
    assert not report(load(BASELINE), load(fixture)).passes


def test_every_class_that_needs_the_severity_file_is_listed_in_the_documented_table():
    rows = severity_rows()
    assert len(rows) == len(severity_file().strip().splitlines())
    assert {BREAKING[f][0] for f in NEEDS_SEVERITY_FILE} == {
        re.sub(r"\s*\(.*\)", "", row["Class it gates"]).strip("`") for row in rows
    }
