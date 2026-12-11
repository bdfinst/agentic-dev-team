"""The documented REST consumer rules and the real request validation tool.

`references/rest/consumer-tests.md` documents the checks, the variants, the
mutation rows, the report, and the tool for each stack. These tests show that:

- the documented checks, variants, and mutation rows are the ones that the
  evaluator and the client modes have, and the mutation section links to the
  shared rules and adds only its rows;
- the report examples are what the evaluator prints;
- the documented tool for each stack is the one that tool-stacks suggests; and
- Prism, the suggested tool of the `node` stack, agrees with the evaluator on the
  requests that a client sends, gives the signal that the doc names, and serves
  the documented error example that the tolerance run serves.

The Prism tests skip when the tool is absent and `CI` is unset. With `CI` set and
the tool absent, they fail.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request

import pytest
from contract_testing_conformance_stub import Response
from contract_testing_consumer_client import (
    CALLS_UNDEFINED_OPERATION,
    MODES,
    OMITS_REQUIRED_FIELD,
    REJECTS_ERROR_RESPONSE,
    SENDS_WRONG_TYPE,
    TOLERANT,
    ApiError,
    OrdersClient,
)
from contract_testing_consumer_evaluator import (
    CHECKS,
    DOCUMENTED_ERROR,
    FAILED,
    NOT_APPLICABLE,
    PASSED,
    VARIANTS,
    Recorder,
    calls,
    tolerance_check,
    variants,
)
from contract_testing_consumer_support import (
    CONSUMER_DOC,
    PROVIDER_DOC,
    ROWS,
    SPEC,
    SUITE,
    TOOL_STACKS,
    TOOL_TIMEOUT_SECONDS,
    load_spec,
    run_mode,
)
from skill_doc_helpers import h2_section, headings_outside_code, table_rows

DOC_TEXT = CONSUMER_DOC.read_text(encoding="utf-8")
NUMBERED_STEP = re.compile(r"^\d+\. ", re.MULTILINE)
STACKS = ("node", "spring-boot", "dotnet", "cli")
REQUEST_TYPE = "Consumer request validation"
TOLERANCE_TYPE = "Consumer tolerance"


def unquoted(row: dict[str, str]) -> dict[str, str]:
    return {key: value.strip("`") for key, value in row.items()}


def documented(section: str, key: str) -> dict[str, dict[str, str]]:
    return {
        row[key]: row
        for row in map(unquoted, table_rows(h2_section(DOC_TEXT, section)))
    }


def text_blocks(name: str) -> list[list[str]]:
    """The `text` fenced blocks of the `## <name>` section of the doc, each as lines."""
    section = re.search(
        rf"^## {name}\n(.*?)(?=^## |\Z)", DOC_TEXT, re.DOTALL | re.MULTILINE
    )
    return [
        block.strip().splitlines()
        for block in re.findall(r"```text\n(.*?)```", section[1], re.DOTALL)
    ]


def suggested_tools() -> dict[str, tuple[str, str, str]]:
    """Each stack key to the suggested request validation tool, the suggested
    tolerance tool, and the pin of the first."""
    text = TOOL_STACKS.read_text(encoding="utf-8")
    found = {}
    for key in STACKS:
        tools = {
            row["Test type"]: (row["Tool"], row["Pin"])
            for row in table_rows(h2_section(text, key))
            if row["Role"] == "suggested"
        }
        request, tolerance = tools[REQUEST_TYPE], tools[TOLERANCE_TYPE]
        found[key] = (request[0], tolerance[0], request[1])
    return found


# --- the documented checks, variants, and mutation rows ------------------------


def test_the_documented_checks_and_the_evaluator_name_the_same_checks():
    assert set(documented("Checks", "Check")) == set(CHECKS)


def test_each_documented_requirement_and_fix_hint_is_the_one_the_evaluator_uses():
    for name, row in documented("Checks", "Check").items():
        assert row["Requirement"] == CHECKS[name].requirement
        assert row["Fix hint"] == CHECKS[name].hint


def test_the_documented_variants_are_the_five_of_the_evaluator_in_its_order():
    rows = documented("Tolerance tests", "Variant")
    assert list(rows) == list(VARIANTS)
    for name, row in rows.items():
        assert row["Requirement"] == CHECKS[tolerance_check(name)].requirement
        assert row["Not applicable when"].lower().rstrip(".") == NOT_APPLICABLE[name]


def test_each_mutation_row_is_a_client_mode_that_must_fail_the_check_that_it_names():
    rows = documented("Mutations", "Mutation")
    assert set(rows) == set(MODES) - {TOLERANT}
    for mode, (check, _) in ROWS.items():
        assert rows[mode]["Expected failing check"] == check


def test_the_mutation_section_links_to_the_shared_rules_and_adds_only_its_rows():
    section = h2_section(DOC_TEXT, "Mutations")
    assert "(provider-tests.md#mutations)" in section
    assert "Mutations" in headings_outside_code(
        PROVIDER_DOC.read_text(encoding="utf-8"), 2
    )
    assert NUMBERED_STEP.search(section) is None


def test_the_report_examples_are_what_the_evaluator_prints():
    failing, passing = text_blocks("Failure message")
    assert failing == run_mode(OMITS_REQUIRED_FIELD).lines()
    assert passing == run_mode(TOLERANT).lines()


def test_the_tools_table_names_the_tools_that_tool_stacks_suggests():
    rows = documented("Tools", "Stack")
    assert {
        stack: (row["Request validation"], row["Tolerance"])
        for stack, row in rows.items()
    } == {stack: tools[:2] for stack, tools in suggested_tools().items()}


def prism_signals() -> dict[str, str]:
    """Each request check to the signal that the doc says Prism gives for it."""
    tools = h2_section(DOC_TEXT, "Tools")
    return {
        row["Check"]: row["Prism signal"]
        for row in map(
            unquoted, table_rows(tools[tools.index("| Check | Prism signal |") :])
        )
    }


# --- the real request validation tool -----------------------------------------


@pytest.fixture(scope="module")
def prism_url():
    binary = shutil.which("prism")
    if binary is None:
        if os.environ.get("CI"):
            pytest.fail("prism is not installed, and CI requires it")
        pytest.skip("prism is not installed")
    pin = suggested_tools()["node"][2]
    version = subprocess.run(
        [binary, "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=TOOL_TIMEOUT_SECONDS,
    ).stdout
    assert pin in version, f"tool-stacks pins prism {pin}; found {version!r}"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen(
        [binary, "mock", str(SPEC), "-p", str(port), "-h", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + TOOL_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.2)
        else:
            pytest.fail("prism did not start")
        yield f"http://127.0.0.1:{port}"
    finally:
        process.terminate()
        process.wait(timeout=TOOL_TIMEOUT_SECONDS)


def http_send(base_url: str, prefer: str | None = None):
    """A transport that sends the request to `base_url`, with a `Prefer` header."""

    def send(request) -> Response:
        headers = dict(request.headers)
        if prefer:
            headers["Prefer"] = prefer
        outgoing = urllib.request.Request(
            base_url + request.path,
            data=None if request.body is None else request.body.encode(),
            method=request.method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(outgoing, timeout=30) as reply:
                return Response(reply.status, reply.read().decode())
        except urllib.error.HTTPError as error:
            return Response(error.code, error.read().decode())

    return send


def replies_to_requests_of(mode: str, base_url: str) -> list[Response]:
    doc = load_spec()
    recorder = Recorder(doc)
    client = OrdersClient(recorder, mode)
    for call in calls(doc):
        SUITE.CALLS[call.operation](client, call)
    return [http_send(base_url)(request) for request in recorder.requests]


def signal(reply: Response) -> str:
    """What the tool names for a rejected request: its error type, or its status."""
    kind = json.loads(reply.body).get("type")
    return kind.split("#")[-1] if kind else f"`{reply.status}`"


REQUEST_MODES = [
    TOLERANT,
    OMITS_REQUIRED_FIELD,
    SENDS_WRONG_TYPE,
    CALLS_UNDEFINED_OPERATION,
]


@pytest.mark.parametrize("mode", REQUEST_MODES)
def test_prism_rejects_the_requests_that_the_evaluator_fails_and_names_the_signal(
    prism_url, mode
):
    replies = replies_to_requests_of(mode, prism_url)
    rejected = [reply for reply in replies if reply.status >= 400]
    assert bool(rejected) == (not run_mode(mode).passes)
    if mode != TOLERANT:
        assert signal(rejected[0]) in prism_signals()[ROWS[mode][0]]


def test_prism_serves_the_documented_error_example_that_the_tolerance_run_serves(
    prism_url,
):
    doc = load_spec()
    (served,) = [
        item
        for item in variants(doc)
        if item.variant == DOCUMENTED_ERROR and item.status == 404
    ]
    call = next(c for c in calls(doc) if c.operation == served.operation)
    recorder = Recorder(doc)
    SUITE.CALLS[call.operation](OrdersClient(recorder), call)
    reply = http_send(prism_url, prefer="code=404")(recorder.requests[0])
    assert (reply.status, json.loads(reply.body)) == (served.status, served.body)


@pytest.mark.parametrize(
    ("mode", "result"), [(TOLERANT, PASSED), (REJECTS_ERROR_RESPONSE, FAILED)]
)
def test_a_client_reads_the_error_that_prism_serves_as_the_evaluator_says(
    prism_url, mode, result
):
    doc = load_spec()
    call = next(c for c in calls(doc) if c.operation == "GET /orders/{id}")
    client = OrdersClient(http_send(prism_url, prefer="code=404"), mode)
    if result == PASSED:
        reply = SUITE.CALLS[call.operation](client, call)
        assert isinstance(reply, ApiError)
        SUITE.check_reads_interface(reply, True)
    else:
        with pytest.raises(KeyError):
            SUITE.CALLS[call.operation](client, call)
    assert run_mode(mode).variants[DOCUMENTED_ERROR] == result
