"""The REST provider fuzzing of the contract-testing skill.

`references/rest/fuzz-tests.md` defines three checks. These tests show that:

- a reference evaluator fails each seeded-bad stub provider on exactly its own
  check, and its report shows the failing request, the status, the seed, and the
  replay command;
- a conforming provider passes, and the report lists a non-zero count of requests
  that equals what the provider received, and the seed;
- a spec with no secured operation reports the credential check as not applicable
  and does not fail;
- each check can fail: a check broken to never fire, to always fire, to send
  nothing, or to skip a bound makes the matching test fail;
- the documented checks, hints, kinds, and command match the evaluator and the
  tool-stacks table; and
- the documented command, run by the real fuzz tool against the same stub on the
  same fixtures, passes and fails the same providers as the evaluator.

Two runs with one seed giving one result is not tested here: the run does not fix
the seed yet.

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
from contract_testing_fuzz_evaluator import (
    BOUNDARY,
    CHECKS,
    CREDENTIALS,
    FUZZ_COMMAND,
    MALFORMED,
    NOT_APPLICABLE,
    Probe,
    boundary_probes,
    malformed_probes,
    replay_command,
    run,
)
from contract_testing_fuzz_stub import (
    CONFORMING,
    CREDENTIAL_HEADER,
    MODES,
    REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM,
    SERVER_ERROR_ON_MALFORMED_REQUEST,
    UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS,
    VALID_CREDENTIAL,
    orders_provider,
    sender,
)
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
CREDENTIALS_HEADERS = ((CREDENTIAL_HEADER, VALID_CREDENTIAL),)
FUZZ_TIMEOUT_SECONDS = 180

# The rows of the scenario outline: the defect, the stub mode that has it, and
# the one check that must fail.
DEFECT_ROWS = {
    "returns a 5xx for a malformed request": (
        SERVER_ERROR_ON_MALFORMED_REQUEST,
        MALFORMED,
    ),
    "rejects a valid boundary request": (
        REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM,
        BOUNDARY,
    ),
    "returns an undocumented status for missing credentials": (
        UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS,
        CREDENTIALS,
    ),
}


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def run_against(mode: str, checks=None, *, spec: str = SECURED_SPEC, secured=True):
    """The evaluator's run of `spec` against a stub provider in `mode`, and the
    number of requests that the provider received."""
    credentials = CREDENTIALS_HEADERS if secured else ()
    with orders_provider(mode, secured=secured) as provider:
        result = run(
            load(spec), sender(provider.base_url), SEED, credentials, checks=checks
        )
        return result, len(provider.received)


def assert_seeded_bad_provider_fails_only_its_check(mode: str, check: str, checks):
    result, _ = run_against(mode, checks)
    assert {finding.check for finding in result.findings} == {check}
    assert not result.passes
    for finding in result.findings:
        message = finding.render()
        assert "\n" not in message
        assert message.count("Fix:") == 1
        assert (
            f"`{finding.probe.request.method} {finding.probe.request.path}`" in message
        )
        assert f"returned status `{finding.status}`" in message


def assert_compliant_provider_passes(checks):
    result, received = run_against(CONFORMING, checks)
    assert result.findings == []
    assert result.requests > 0
    assert result.requests == received


# --- fixtures and the stub -------------------------------------------------


def test_every_stub_mode_is_the_conforming_one_or_backs_an_outline_row():
    assert {CONFORMING, *(mode for mode, _ in DEFECT_ROWS.values())} == set(MODES)


def test_every_check_has_a_seeded_bad_provider():
    assert {check for _, check in DEFECT_ROWS.values()} == set(CHECKS)


def test_every_fixture_is_the_secured_spec_or_the_one_without_security():
    on_disk = {path.name for path in FIXTURES.glob("*.json")}
    assert on_disk == {SECURED_SPEC, OPEN_SPEC}


# --- a seeded-bad provider fails exactly its check -----------------------


@pytest.mark.parametrize("defect", DEFECT_ROWS)
def test_each_seeded_bad_provider_fails_exactly_its_check_and_shows_the_request(
    defect,
):
    mode, check = DEFECT_ROWS[defect]
    assert_seeded_bad_provider_fails_only_its_check(mode, check, CHECKS)


@pytest.mark.parametrize("defect", DEFECT_ROWS)
def test_the_failure_report_ends_with_the_count_the_seed_and_the_replay_command(
    defect,
):
    mode, _ = DEFECT_ROWS[defect]
    result, received = run_against(mode)
    assert result.lines()[-3:] == [
        f"requests: {received}",
        f"seed: {SEED}",
        f"replay: {replay_command(SEED)}",
    ]


# An oracle that does not share code with the evaluator: the full message.
LITERAL_FIRST_FINDINGS = {
    SERVER_ERROR_ON_MALFORMED_REQUEST: (
        "malformed-request-server-error #/paths/~1orders/post "
        "Request `POST /orders` with body `{not json` returned status `500`. "
        "Fix: return a 4xx status for a malformed request, not a 5xx status."
    ),
    REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM: (
        "boundary-request-rejected #/paths/~1orders/post "
        'Request `POST /orders` with body `{"sku": "aaaaaaaaaa", "quantity": 100}` '
        "returned status `400`. "
        "Fix: accept a request whose value is at a documented minimum or maximum."
    ),
    UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS: (
        "credential-status-undocumented #/paths/~1orders/post "
        'Request `POST /orders` with body `{"sku": "aaaaaaaaaa", "quantity": 50}` '
        "and no credentials returned status `403`. "
        "Fix: return a status that the operation documents "
        "for missing or invalid credentials."
    ),
}


@pytest.mark.parametrize("mode", LITERAL_FIRST_FINDINGS)
def test_a_failure_reads_exactly_as_the_literal_oracle_says(mode):
    result, _ = run_against(mode)
    assert result.lines()[0] == LITERAL_FIRST_FINDINGS[mode]


def test_the_boundary_check_finds_one_finding_for_the_one_rejected_bound():
    result, _ = run_against(REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM)
    assert [f.probe.kind for f in result.findings] == ["boundary:quantity"]


def test_a_bad_credential_is_checked_for_each_secured_operation_both_ways():
    result, _ = run_against(UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS)
    assert sorted((f.probe.operation, f.probe.kind) for f in result.findings) == [
        ("GET /orders/{id}", "invalid-credentials"),
        ("GET /orders/{id}", "missing-credentials"),
        ("POST /orders", "invalid-credentials"),
        ("POST /orders", "missing-credentials"),
    ]


# --- a compliant provider passes -----------------------------------------


def test_a_compliant_provider_passes_with_a_non_zero_count_of_requests():
    assert_compliant_provider_passes(CHECKS)


def test_a_compliant_report_lists_the_count_and_the_seed_and_no_replay_command():
    result, received = run_against(CONFORMING)
    assert result.lines() == [f"requests: {received}", f"seed: {SEED}"]


# --- a spec with no secured operation skips the credential check ---------


def test_a_spec_with_no_security_requirement_reports_the_credential_check_as_skipped():
    result, _ = run_against(CONFORMING, spec=OPEN_SPEC, secured=False)
    assert result.passes
    assert result.credential_check == NOT_APPLICABLE
    assert result.lines()[-1] == (
        "credential check: not applicable (no operation has a security requirement)"
    )


def test_a_spec_with_no_security_requirement_sends_no_credential_request():
    without_credential_check = {k: v for k, v in CHECKS.items() if k != CREDENTIALS}
    open_run, _ = run_against(CONFORMING, spec=OPEN_SPEC, secured=False)
    other_run, _ = run_against(
        CONFORMING, without_credential_check, spec=OPEN_SPEC, secured=False
    )
    assert open_run.requests == other_run.requests


def test_a_spec_with_a_secured_operation_does_not_report_the_check_as_skipped():
    result, _ = run_against(CONFORMING)
    assert result.credential_check != NOT_APPLICABLE
    assert not any("not applicable" in line for line in result.lines())


def test_an_operation_that_sets_an_empty_requirement_is_not_secured():
    spec = load(SECURED_SPEC)
    for item in spec["paths"].values():
        for operation in item.values():
            operation["security"] = [{}, {"apiKey": []}]
    sent = []
    result = run(spec, lambda request: sent.append(request) or 400, SEED)
    assert result.credential_check == NOT_APPLICABLE


# --- the requests that each check sends ------------------------------------


def probes(generate) -> list[Probe]:
    return list(generate(load(SECURED_SPEC), CREDENTIALS_HEADERS))


def test_the_malformed_requests_cover_each_documented_kind_for_the_orders_spec():
    assert {p.kind for p in probes(malformed_probes)} == documented_kinds()


def test_the_boundary_requests_hold_each_bound_of_each_field():
    bounds = {
        (json.loads(p.request.body)[name], name)
        for p in probes(boundary_probes)
        for name in ("sku", "quantity")
        if p.kind == f"boundary:{name}"
    }
    assert bounds == {
        ("a", "sku"),
        ("a" * 20, "sku"),
        (1, "quantity"),
        (100, "quantity"),
    }


def test_a_boundary_request_keeps_its_other_fields_off_their_bounds():
    for probe in probes(boundary_probes):
        body = json.loads(probe.request.body)
        field = probe.kind.split(":")[1]
        other = "quantity" if field == "sku" else "sku"
        assert body[other] in (50, "a" * 10)


# --- each check can fail ---------------------------------------------------


def never_fires(_probe, _status) -> bool:
    return False


def always_fires(_probe, _status) -> bool:
    return True


def sends_nothing(_doc, _headers):
    return iter(())


def skips_the_maximum(doc, headers):
    return (
        p
        for p in boundary_probes(doc, headers)
        if '"quantity": 100' not in p.request.body
    )


def mutate(check: str, **replacement) -> dict:
    return {**CHECKS, check: CHECKS[check]._replace(**replacement)}


@pytest.mark.parametrize("defect", DEFECT_ROWS)
def test_a_check_that_never_fires_fails_its_seeded_bad_test(defect):
    mode, check = DEFECT_ROWS[defect]
    with pytest.raises(AssertionError):
        assert_seeded_bad_provider_fails_only_its_check(
            mode, check, mutate(check, fails=never_fires)
        )


@pytest.mark.parametrize("check", CHECKS)
def test_a_check_that_always_fires_fails_the_compliant_provider_test(check):
    with pytest.raises(AssertionError):
        assert_compliant_provider_passes(mutate(check, fails=always_fires))


@pytest.mark.parametrize("defect", DEFECT_ROWS)
def test_a_check_that_fires_on_another_checks_defect_fails_that_test(defect):
    mode, check = DEFECT_ROWS[defect]
    other = next(name for name in CHECKS if name != check)
    with pytest.raises(AssertionError):
        assert_seeded_bad_provider_fails_only_its_check(
            mode, check, mutate(other, fails=always_fires)
        )


@pytest.mark.parametrize("check", CHECKS)
def test_a_check_that_sends_nothing_fails_the_compliant_provider_test_by_count(check):
    only_this_check = {check: CHECKS[check]._replace(probes=sends_nothing)}
    with pytest.raises(AssertionError):
        assert_compliant_provider_passes(only_this_check)


def test_a_boundary_check_that_skips_the_maximum_fails_its_seeded_bad_test():
    with pytest.raises(AssertionError):
        assert_seeded_bad_provider_fails_only_its_check(
            REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM,
            BOUNDARY,
            mutate(BOUNDARY, probes=skips_the_maximum),
        )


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


def test_the_documented_checks_and_the_evaluator_name_the_same_checks():
    assert set(documented_checks()) == set(CHECKS)


def test_each_documented_requirement_and_fix_hint_is_the_one_the_evaluator_uses():
    for name, row in documented_checks().items():
        assert row["Requirement"] == CHECKS[name].requirement
        assert row["Fix hint"] == CHECKS[name].hint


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


def test_the_evaluators_replay_command_is_the_documented_command_of_the_local_stacks():
    for stack in ("node", "spring-boot", "dotnet"):
        assert documented_commands()[stack] == FUZZ_COMMAND


def test_the_replay_command_holds_the_seed_and_no_other_placeholder_of_the_seed():
    command = replay_command(SEED)
    assert "--seed 42 " in command
    assert "<seed>" not in command


# --- the documented command, run by the real tool ----------------------------


def find_schemathesis() -> str | None:
    return shutil.which("schemathesis")


@pytest.fixture(scope="module")
def schemathesis() -> str:
    binary = find_schemathesis()
    if binary is None:
        if os.environ.get("CI"):
            pytest.fail("schemathesis is not installed, and CI requires it")
        pytest.skip("schemathesis is not installed")
    pin = fuzzing_rows()["node"][1]
    version = subprocess.run(
        [binary, "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=FUZZ_TIMEOUT_SECONDS,
    ).stdout
    assert pin in version, f"tool-stacks pins schemathesis {pin}; found {version!r}"
    return binary


def run_schemathesis(
    binary: str,
    base_url: str,
    cwd: Path,
    *,
    spec: str = SECURED_SPEC,
    credential: bool = True,
    phases: str | None = None,
) -> subprocess.CompletedProcess:
    """The `node` command of the doc, with its placeholders filled in, run from
    `cwd`: a scratch directory, so the tool leaves nothing in the repo."""
    command = (
        documented_commands()["node"]
        .replace("<spec>", str(FIXTURES / spec))
        .replace("<base-url>", base_url)
        .replace("<seed>", str(SEED))
    )
    arguments = shlex.split(command)[1:]
    if phases is not None:
        arguments = [
            phases if argument == "coverage,fuzzing" else argument
            for argument in arguments
        ]
    if credential:
        arguments += ["-H", f"{CREDENTIAL_HEADER}: {VALID_CREDENTIAL}"]
    return subprocess.run(
        [binary, *arguments],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        timeout=FUZZ_TIMEOUT_SECONDS,
    )


def tool_run(binary, tmp_path, mode, **options) -> subprocess.CompletedProcess:
    with orders_provider(mode, secured=options.get("credential", True)) as provider:
        return run_schemathesis(binary, provider.base_url, tmp_path, **options)


@pytest.mark.parametrize("defect", DEFECT_ROWS)
def test_the_documented_command_fails_the_provider_that_the_evaluator_fails(
    schemathesis, tmp_path, defect
):
    mode, check = DEFECT_ROWS[defect]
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
    assert f"Seed: {SEED}" in result.stdout


def test_the_documented_command_passes_a_spec_with_no_security_requirement(
    schemathesis, tmp_path
):
    result = tool_run(
        schemathesis, tmp_path, CONFORMING, spec=OPEN_SPEC, credential=False
    )
    assert result.returncode == 0, result.stdout
    assert run_against(CONFORMING, spec=OPEN_SPEC, secured=False)[0].passes


@pytest.mark.parametrize(
    "mode",
    [
        REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM,
        UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS,
    ],
)
def test_the_fuzzing_phase_alone_misses_what_the_coverage_phase_finds(
    schemathesis, tmp_path, mode
):
    result = tool_run(schemathesis, tmp_path, mode, phases="fuzzing")
    assert result.returncode == 0, result.stdout
