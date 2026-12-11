"""The REST provider conformance of the contract-testing skill.

`references/rest/provider-tests.md` defines four checks. These tests show that:

- a reference evaluator fails each seeded-bad stub provider on exactly its own
  check, and its message names the defect;
- the extra-field request example is sent as the spec writes it, a provider that
  accepts it passes, and a provider that rejects it fails;
- a conforming provider passes, with a non-zero count of operations that the
  provider received;
- each check can fail: a check broken to never fire, to always fire, or to send
  nothing, and a replay that skips or changes the extra-field example, make the
  matching test fail;
- the requests come from the examples in the spec file and from nothing else;
- the documented checks, mutation rows, report examples, and command match the
  evaluator, the stub modes, and the tool-stacks table; and
- the documented command, run by the real conformance tool against the same stub on
  the same fixture, passes and fails the same providers as the evaluator.

The real-tool tests skip when the tool is absent and `CI` is unset. With `CI` set
and the tool absent, they fail.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
from contract_testing_conformance_evaluator import (
    BODY_MISMATCH,
    CHECKS,
    CONFORMANCE_COMMAND,
    ERROR_BODY_SHAPE,
    EXCEPTION_RECORDED,
    EXTRA_FIELD_REJECTED,
    NO_EXTRA_FIELD_EXAMPLE,
    STATUS_UNDOCUMENTED,
    cases,
    run,
    schema_problems,
)
from contract_testing_conformance_stub import (
    CONFORMING,
    MODES,
    REJECTS_EXTRA_FIELD,
    UNDOCUMENTED_FIELD,
    WRONG_ERROR_SHAPE,
    WRONG_STATUS,
    Response,
    orders_provider,
    sender,
)
from contract_testing_openapi import EXTRA_FIELD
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
DEFECT_ROWS = {
    "an undocumented field": (
        UNDOCUMENTED_FIELD,
        BODY_MISMATCH,
        ["an undocumented field `internalId`"],
    ),
    "a wrong status code": (
        WRONG_STATUS,
        STATUS_UNDOCUMENTED,
        ["returned status `200`", "documents `201`, `400`"],
    ),
    "an error body of the wrong shape": (
        WRONG_ERROR_SHAPE,
        ERROR_BODY_SHAPE,
        ["missing the required field `code`", "an undocumented field `error`"],
    ),
}
EXTRA_FIELD_ROW = (
    REJECTS_EXTRA_FIELD,
    EXTRA_FIELD_REJECTED,
    ["extra field `giftWrap`"],
)
SEEDED_BAD_ROWS = {**DEFECT_ROWS, "a rejected extra field": EXTRA_FIELD_ROW}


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


def run_against(mode: str, checks=None, *, doc=None, cases_of=None):
    """The evaluator's run against a stub provider in `mode`, and the number of
    requests that the provider received."""
    with orders_provider(mode) as provider:
        result = run(
            load_spec() if doc is None else doc,
            sender(provider.base_url),
            checks,
            cases_of,
        )
        return result, len(provider.received)


def assert_seeded_bad_provider_fails_only_its_check(
    mode: str, check: str, names, checks=None, cases_of=None
):
    result, _ = run_against(mode, checks, cases_of=cases_of)
    assert {finding.check for finding in result.findings} == {check}
    assert not result.passes
    for finding in result.findings:
        message = finding.render()
        assert "\n" not in message
        assert message.count("Fix:") == 1
        assert f"returned status `{finding.status}`" in message
        for name in names:
            assert name in message


def assert_compliant_provider_passes(checks=None, cases_of=None):
    result, received = run_against(CONFORMING, checks, cases_of=cases_of)
    assert result.findings == []
    assert result.operations > 0
    assert result.requests == received


# --- fixtures and the stub -------------------------------------------------


def test_every_stub_mode_is_the_conforming_one_or_backs_a_seeded_bad_row():
    assert {CONFORMING, *(mode for mode, _, _ in SEEDED_BAD_ROWS.values())} == set(
        MODES
    )


def test_every_check_has_a_seeded_bad_provider():
    assert {check for _, check, _ in SEEDED_BAD_ROWS.values()} == set(CHECKS)


def test_the_one_fixture_is_the_orders_spec():
    assert {path.name for path in FIXTURES.glob("*.json")} == {SPEC}


# --- a seeded-bad provider fails exactly its check -------------------------


@pytest.mark.parametrize("defect", SEEDED_BAD_ROWS)
def test_each_seeded_bad_provider_fails_exactly_its_check_and_names_the_defect(defect):
    mode, check, names = SEEDED_BAD_ROWS[defect]
    assert_seeded_bad_provider_fails_only_its_check(mode, check, names)


# An oracle that does not share code with the evaluator: the full first message.
LITERAL_FIRST_FINDINGS = {
    UNDOCUMENTED_FIELD: (
        "response-body-mismatch #/paths/~1orders/post/responses/201 "
        'Request `POST /orders` with body `{"sku": "widget", "quantity": 2}` '
        "returned status `201`. The body has an undocumented field `internalId`. "
        "Fix: make the response body match the schema of this response in the spec."
    ),
    WRONG_STATUS: (
        "status-code-undocumented #/paths/~1orders/post/responses "
        'Request `POST /orders` with body `{"sku": "widget", "quantity": 2}` '
        "returned status `200`. The operation documents `201`, `400`. "
        "Fix: return a status that the operation documents, "
        "or document this status in the spec."
    ),
}


@pytest.mark.parametrize("mode", LITERAL_FIRST_FINDINGS)
def test_a_failure_reads_exactly_as_the_literal_oracle_says(mode):
    result, _ = run_against(mode)
    assert result.lines()[0] == LITERAL_FIRST_FINDINGS[mode]


def test_the_wrong_error_shape_names_each_problem_of_the_one_error_answer():
    result, _ = run_against(WRONG_ERROR_SHAPE)
    (finding,) = result.findings
    assert finding.location == "#/paths/~1orders~1{id}/get/responses/404"
    assert finding.problems == (
        "The body is missing the required field `code`.",
        "The body is missing the required field `message`.",
        "The body has an undocumented field `error`.",
    )


def test_a_wrong_status_is_not_also_judged_by_the_body_of_that_status():
    result, _ = run_against(WRONG_STATUS)
    assert {finding.check for finding in result.findings} == {STATUS_UNDOCUMENTED}


# --- the extra-field request example ----------------------------------------


def sent_requests(doc: dict, cases_of=None) -> list:
    sent = []
    run(doc, lambda request: sent.append(request) or Response(500, ""), None, cases_of)
    return sent


def test_the_run_sends_one_request_for_each_example_of_the_spec_as_it_stands():
    bodies = [
        (
            request.method,
            request.path,
            None if request.body is None else json.loads(request.body),
        )
        for request in sent_requests(load_spec())
    ]
    assert bodies == [
        ("POST", "/orders", {"sku": "widget", "quantity": 2}),
        ("POST", "/orders", {"sku": "widget", "quantity": 2, "giftWrap": True}),
        ("GET", "/orders/o-1", None),
        ("GET", "/orders/o-404", None),
    ]


def test_a_provider_that_accepts_the_extra_field_passes_and_no_replay_is_skipped():
    result, _ = run_against(CONFORMING)
    assert result.passes
    assert result.lines()[-2:] == ["operations: 2", "requests: 4"]


def test_the_extra_field_example_is_the_one_that_holds_a_field_the_schema_does_not_name():
    kinds = {
        json.loads(case.request.body)["sku"]: case.kind
        for case in cases(load_spec())
        if case.request.body
    }
    assert [case.kind for case in cases(load_spec())].count(EXTRA_FIELD) == 1
    assert kinds == {"widget": EXTRA_FIELD}


def test_a_spec_with_no_extra_field_example_reports_the_replay_as_not_applicable():
    doc = spec_with(lambda d: post_examples(d).pop("extra-field"))
    result, _ = run_against(REJECTS_EXTRA_FIELD, doc=doc)
    assert result.passes
    assert result.lines()[-1] == (
        f"extra-field replay: not applicable ({NO_EXTRA_FIELD_EXAMPLE})"
    )


def test_a_closed_request_schema_with_the_recorded_exception_is_not_judged_by_the_replay():
    def record_exception(doc):
        new_order_schema(doc).update(
            additionalProperties=False,
            **{EXCEPTION_KEY: {"reason": "A partner needs it."}},
        )

    result, _ = run_against(REJECTS_EXTRA_FIELD, doc=spec_with(record_exception))
    assert result.passes
    assert result.lines()[-1] == (
        f"extra-field replay: not applicable ({EXCEPTION_RECORDED})"
    )


def test_an_exception_with_no_usable_reason_does_not_excuse_the_rejection():
    def record_blank_exception(doc):
        new_order_schema(doc).update(**{EXCEPTION_KEY: {"reason": "  "}})

    result, _ = run_against(REJECTS_EXTRA_FIELD, doc=spec_with(record_blank_exception))
    assert {finding.check for finding in result.findings} == {EXTRA_FIELD_REJECTED}


def test_a_server_error_on_the_extra_field_example_fails_the_status_check_not_the_replay():
    doc = load_spec()

    def answer(request):
        return Response(
            500 if request.body and "giftWrap" in request.body else 404, "{}"
        )

    findings = run(doc, answer).findings
    assert {f.check for f in findings if f.case.kind == EXTRA_FIELD} == {
        STATUS_UNDOCUMENTED
    }


# --- a compliant provider passes -------------------------------------------


def test_a_compliant_provider_passes_with_a_non_zero_count_of_operations():
    assert_compliant_provider_passes()


def test_a_compliant_report_lists_the_counts_and_nothing_else():
    result, received = run_against(CONFORMING)
    assert result.lines() == ["operations: 2", f"requests: {received}"]


# --- the examples come from the spec file ----------------------------------


def test_a_changed_example_in_the_spec_changes_the_request_that_the_run_sends():
    def rename_sku(doc):
        post_examples(doc)["valid"]["value"]["sku"] = "gadget"
        doc["paths"]["/orders/{id}"]["get"]["parameters"][0]["examples"]["missing"][
            "value"
        ] = "o-405"

    sent = sent_requests(spec_with(rename_sku))
    assert json.loads(sent[0].body)["sku"] == "gadget"
    assert json.loads(sent[1].body)["sku"] == "widget"
    assert sent[3].path == "/orders/o-405"


def test_an_input_with_no_example_gets_a_value_that_follows_its_schema():
    def drop_examples(doc):
        del doc["paths"]["/orders/{id}"]["get"]["parameters"][0]["examples"]
        del post_examples(doc)["valid"], post_examples(doc)["extra-field"]
        del doc["paths"]["/orders"]["post"]["requestBody"]["content"][
            "application/json"
        ]["examples"]

    sent = sent_requests(spec_with(drop_examples))
    assert [request.path for request in sent] == ["/orders", "/orders/a"]
    assert json.loads(sent[0].body) == {"sku": "a", "quantity": 1}


# --- each check can fail ---------------------------------------------------


def never_fires(_exchange) -> list[str]:
    return []


def always_fires(_exchange) -> list[str]:
    return ["A problem."]


def sends_nothing(_doc):
    return iter(())


def skips_the_extra_field_example(doc):
    return (case for case in cases(doc) if case.kind != EXTRA_FIELD)


def removes_the_extra_field_before_sending(doc):
    for case in cases(doc):
        if case.kind == EXTRA_FIELD:
            body = json.loads(case.request.body)
            for name in case.extra_fields:
                del body[name]
            case = case._replace(request=case.request._replace(body=json.dumps(body)))
        yield case


def mutate(check: str, **replacement) -> dict:
    return {**CHECKS, check: CHECKS[check]._replace(**replacement)}


@pytest.mark.parametrize("defect", SEEDED_BAD_ROWS)
def test_a_check_that_never_fires_fails_its_seeded_bad_test(defect):
    mode, check, names = SEEDED_BAD_ROWS[defect]
    with pytest.raises(AssertionError):
        assert_seeded_bad_provider_fails_only_its_check(
            mode, check, names, mutate(check, problems=never_fires)
        )


@pytest.mark.parametrize("check", CHECKS)
def test_a_check_that_always_fires_fails_the_compliant_provider_test(check):
    with pytest.raises(AssertionError):
        assert_compliant_provider_passes(mutate(check, problems=always_fires))


@pytest.mark.parametrize("defect", SEEDED_BAD_ROWS)
def test_a_check_that_fires_on_another_checks_defect_fails_that_test(defect):
    mode, check, names = SEEDED_BAD_ROWS[defect]
    other = next(name for name in CHECKS if name != check)
    with pytest.raises(AssertionError):
        assert_seeded_bad_provider_fails_only_its_check(
            mode, check, names, mutate(other, problems=always_fires)
        )


def test_a_run_that_sends_nothing_fails_the_compliant_provider_test_by_count():
    with pytest.raises(AssertionError):
        assert_compliant_provider_passes(cases_of=sends_nothing)


def test_a_spec_with_no_operation_does_not_pass():
    result = run(
        {"openapi": "3.0.3", "paths": {}}, lambda _request: Response(200, "{}")
    )
    assert result.operations == 0
    assert not result.passes


@pytest.mark.parametrize(
    "replay", [skips_the_extra_field_example, removes_the_extra_field_before_sending]
)
def test_a_replay_that_skips_or_changes_the_extra_field_example_fails_its_seeded_bad_test(
    replay,
):
    mode, check, names = EXTRA_FIELD_ROW
    with pytest.raises(AssertionError):
        assert_seeded_bad_provider_fails_only_its_check(
            mode, check, names, cases_of=replay
        )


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


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"id": "a", "tags": [], "note": None, "state": "open"}, []),
        (
            {"id": "a", "tags": [], "extra": 1},
            ["The body has an undocumented field `extra`."],
        ),
        ({"tags": []}, ["The body is missing the required field `id`."]),
        (
            {"id": 5, "tags": []},
            ["The field `id` is an integer, and the schema asks for a string."],
        ),
        (
            {"id": "a", "tags": [1, "x"]},
            ["The field `tags[1]` is a string, and the schema asks for an integer."],
        ),
        (
            {"id": "a", "tags": [], "state": "gone"},
            ["The field `state` holds `gone`, which the schema does not list."],
        ),
        (
            {"id": None, "tags": []},
            ["The field `id` is null, and the schema does not allow null."],
        ),
        (
            {"id": "a", "tags": [], "owner": {"nick": "x"}},
            [
                "The field `owner` is missing the required field `owner.name`.",
                "The field `owner` has an undocumented field `owner.nick`.",
            ],
        ),
        ([], ["The body is an array, and the schema asks for an object."]),
    ],
)
def test_a_body_is_judged_by_type_enum_required_closed_and_items_rules(value, expected):
    assert schema_problems({}, ORDER, value) == expected


@pytest.mark.parametrize("key", ["4XX", "default"])
def test_a_status_that_the_spec_documents_by_range_or_default_is_documented(key):
    def document_404_by(doc):
        responses = doc["paths"]["/orders/{id}"]["get"]["responses"]
        responses[key] = responses.pop("404")

    doc = spec_with(document_404_by)
    result = run(doc, lambda request: Response(404, '{"code": "c", "message": "m"}'))
    assert STATUS_UNDOCUMENTED not in {
        finding.check
        for finding in result.findings
        if finding.case.operation == "GET /orders/{id}"
    }


def test_a_body_that_is_not_json_fails_the_error_body_check():
    result = run(load_spec(), lambda request: Response(404, "not json"))
    assert {f.problems for f in result.findings if f.check == ERROR_BODY_SHAPE} == {
        ("The body is not JSON.",)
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


def test_the_documented_checks_and_the_evaluator_name_the_same_checks():
    assert set(documented_checks()) == set(CHECKS)


def test_each_documented_requirement_and_fix_hint_is_the_one_the_evaluator_uses():
    for name, row in documented_checks().items():
        assert row["Requirement"] == CHECKS[name].requirement
        assert row["Fix hint"] == CHECKS[name].hint


def test_each_mutation_row_is_a_stub_mode_that_must_fail_the_check_that_it_names():
    rows = documented_mutations()
    assert set(rows) == set(MODES) - {CONFORMING}
    for defect, (mode, check, _) in SEEDED_BAD_ROWS.items():
        assert rows[mode]["Expected failing check"] == check, defect


def test_the_report_examples_are_what_the_evaluator_prints():
    failing, passing = text_blocks("Failure message")
    (replay,) = text_blocks("Extra-field request")
    broken, _ = run_against(UNDOCUMENTED_FIELD)
    assert failing == [broken.lines()[0], *broken.lines()[-2:]]
    assert passing == run_against(CONFORMING)[0].lines()
    no_example = spec_with(lambda d: post_examples(d).pop("extra-field"))
    assert replay == run_against(CONFORMING, doc=no_example)[0].lines()[-1:]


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


def test_the_evaluators_command_is_the_documented_command_of_the_local_stacks():
    for stack in ("node", "spring-boot", "dotnet"):
        assert documented_commands()[stack] == CONFORMANCE_COMMAND


def test_each_command_sends_the_examples_only_and_keeps_the_cache_out_of_the_project():
    for stack, command in documented_commands().items():
        assert "--phases examples " in command, stack
        assert "--generation-database none" in command, stack


# --- the documented command, run by the real tool ----------------------------


@pytest.fixture(scope="module")
def schemathesis() -> str:
    binary = shutil.which("schemathesis")
    if binary is None:
        if os.environ.get("CI"):
            pytest.fail("schemathesis is not installed, and CI requires it")
        pytest.skip("schemathesis is not installed")
    pin = conformance_rows()["node"][1]
    version = subprocess.run(
        [binary, "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=TOOL_TIMEOUT_SECONDS,
    ).stdout
    assert pin in version, f"tool-stacks pins schemathesis {pin}; found {version!r}"
    return binary


def run_schemathesis(
    binary: str, base_url: str, cwd: Path
) -> subprocess.CompletedProcess:
    """The `node` command of the doc, with its placeholders filled in, run from
    `cwd`: a scratch directory, so the tool leaves nothing in the repo."""
    command = (
        documented_commands()["node"]
        .replace("<spec>", str(FIXTURES / SPEC))
        .replace("<base-url>", base_url)
    )
    return subprocess.run(
        [binary, *shlex.split(command)[1:]],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        timeout=TOOL_TIMEOUT_SECONDS,
    )


def tool_run(binary, tmp_path, mode) -> subprocess.CompletedProcess:
    with orders_provider(mode) as provider:
        return run_schemathesis(binary, provider.base_url, tmp_path)


@pytest.mark.parametrize("defect", SEEDED_BAD_ROWS)
def test_the_documented_command_fails_the_provider_that_the_evaluator_fails(
    schemathesis, tmp_path, defect
):
    mode, check, _ = SEEDED_BAD_ROWS[defect]
    result = tool_run(schemathesis, tmp_path, mode)
    assert not run_against(mode)[0].passes
    assert result.returncode == 1, result.stdout
    assert documented_checks()[check]["Tool signal"] in result.stdout


def test_the_documented_command_passes_the_provider_that_the_evaluator_passes(
    schemathesis, tmp_path
):
    result = tool_run(schemathesis, tmp_path, CONFORMING)
    assert run_against(CONFORMING)[0].passes
    assert result.returncode == 0, result.stdout
    generated = re.search(r"(\d+) generated, (\d+) passed", result.stdout)
    assert generated and generated[1] == generated[2] and int(generated[1]) > 0
