"""Structure of contract-testing/references/contract-artifacts.md: the API-type
table, the other-tool table, the draft rules, and the ban on enabling Microcks
AI Copilot anywhere in the skill. No test starts a container."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import PLUGIN_ROOT, all_fenced_blocks, h2_section, table_rows

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
ARTIFACTS_FILE = SKILL_DIR / "references" / "contract-artifacts.md"

EXPECTED_RUNNER_BY_API = {
    "REST": {"OPEN_API_SCHEMA"},
    "Events": {"ASYNC_API_SCHEMA"},
    "gRPC": {"GRPC_PROTOBUF"},
    "GraphQL": {"GRAPHQL_SCHEMA"},
    "SOAP": {"SOAP_HTTP", "SOAP_UI"},
}
EXPECTED_TOOLS = ["Pact", "Spring Cloud Contract", "Specmatic"]
# Stop conditions each section of the references hands off to.
EXPECTED_CONDITIONS = {
    "Existing contract artifact": {"unparseable-artifact"},
    "Drafts": {"draft-declined", "drafts-unapproved"},
    "Other contract tools": {"other-tool-declined", "other-tool-unattended"},
}
# The property keys, then the key prefix, in the order the section names them.
COPILOT_SPANS = ["ai-copilot.enabled", "ai-copilot.openai.*", "ai-copilot"]
UNCOVERED_REASON = "no examples"
# Where the Redaction table says to withhold or replace a secret, in order.
REDACTION_PLACES = [
    "Drafted examples",
    "Values from the project",
    "Setup-error cause lines",
    "Reports",
]
# The places that replace a secret with a marker rather than avoid copying it.
REDACTION_MARKER = "<redacted>"
REDACTING_PLACES = {"Setup-error cause lines", "Reports"}

# Any spelling of the Microcks AI Copilot setting: the property key
# `ai-copilot.*`, or its environment-variable form `AI_COPILOT_*`.
COPILOT_SETTING_PATTERN = re.compile(r"ai[-_]copilot", re.IGNORECASE)
# An assignment that turns the Copilot on, in prose or in a block.
COPILOT_ENABLE_PATTERN = re.compile(
    r"ai[-_]copilot[\w.-]*\s*[=:]\s*true", re.IGNORECASE
)
# A result value as code, alone or in a result line: SKILL.md owns these.
RESULT_VALUE_PATTERN = re.compile(
    r"`(?:contract-testing-result: )?(?:passed|draft-only|blocked|not-run|failed)`"
)
RUNNER_TOKEN_PATTERN = re.compile(r"`([A-Z_]+)`")
CODE_SPAN_PATTERN = re.compile(r"`([^`]+)`")
CONDITION_REF_PATTERN = re.compile(r"`([a-z]+(?:-[a-z]+)+)` condition")
UNCOVERED_REASON_PATTERN = re.compile(r'uncovered with the reason "([^"]+)"')
# A value that looks like a credential: an auth header with a token, a cloud
# key id, a private key header, or a secret-named setting with a literal value.
# A placeholder in angle brackets or a `example` value is not a credential.
CREDENTIAL_PATTERN = re.compile(
    r"\b(?:Bearer|Basic)\s+(?!<)[A-Za-z0-9._~+/=-]{8,}"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b(?:password|passwd|secret|token|api[_-]?key)\b\s*[=:]\s*"
    r"(?!<|example|\"?<)[^\s<>,;]{4,}",
    re.IGNORECASE,
)


@pytest.fixture(scope="module")
def artifacts_text() -> str:
    return ARTIFACTS_FILE.read_text(encoding="utf-8")


def copilot_settings_in_fences(text: str) -> list[str]:
    """Lines inside any fenced block (tagged or not) that name the Copilot setting."""
    return [
        line.strip()
        for block in all_fenced_blocks(text)
        for line in block.splitlines()
        if COPILOT_SETTING_PATTERN.search(line)
    ]


def runners_by_api(rows: list[dict[str, str]]) -> dict[str, set[str]]:
    return {
        row["API"]: set(RUNNER_TOKEN_PATTERN.findall(row["Runner"])) for row in rows
    }


def soap_clauses(rows: list[dict[str, str]]) -> dict[str, str]:
    """The SOAP row's runner cell split into one clause per runner, keyed by the
    runner the clause names. Raises `ValueError` when a clause names no runner or
    more than one."""
    cell = next(row["Runner"] for row in rows if row["API"] == "SOAP")
    clauses = {}
    for clause in cell.split(";"):
        runners = RUNNER_TOKEN_PATTERN.findall(clause)
        if len(runners) != 1:
            raise ValueError(f"expected one runner in {clause.strip()!r}")
        clauses[runners[0]] = clause.strip()
    return clauses


# contract-pin: schema-field: SOAP runner selection clauses, one per runner
def test_soap_row_picks_soap_ui_for_assertions_and_soap_http_otherwise(artifacts_text):
    clauses = soap_clauses(table_rows(h2_section(artifacts_text, "API types")))
    assert set(clauses) == {"SOAP_UI", "SOAP_HTTP"}
    assert "assertions" in clauses["SOAP_UI"]
    assert "no assertions" not in clauses["SOAP_UI"]
    assert "SoapUI project" in clauses["SOAP_UI"]
    assert "WSDL" in clauses["SOAP_HTTP"]
    assert "no assertions" in clauses["SOAP_HTTP"]


@pytest.mark.parametrize(
    "cell",
    ["`SOAP_HTTP` or `SOAP_UI`", "for a WSDL", "`SOAP_UI` for assertions; for a WSDL"],
)
def test_soap_clause_check_rejects_a_clause_without_exactly_one_runner(cell):
    rows = [{"API": "SOAP", "Runner": cell}]
    with pytest.raises(ValueError, match="expected one runner"):
        soap_clauses(rows)


def test_api_type_table_has_one_row_per_api_type(artifacts_text):
    rows = table_rows(h2_section(artifacts_text, "API types"))
    assert [row["API"] for row in rows] == list(EXPECTED_RUNNER_BY_API)
    assert [row["API"] for row in rows if not row["Contract artifact"]] == []


def runner_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the API-type rows do not map each API to its runners: a missing API,
    an unexpected API, or an API with other runners than expected."""
    found = runners_by_api(rows)
    problems = [
        f"missing API {api}" for api in EXPECTED_RUNNER_BY_API if api not in found
    ]
    problems += [
        f"unexpected API {api}" for api in found if api not in EXPECTED_RUNNER_BY_API
    ]
    problems += [
        f"{api}: runners {sorted(found[api])} differ from {sorted(expected)}"
        for api, expected in EXPECTED_RUNNER_BY_API.items()
        if api in found and found[api] != expected
    ]
    return problems


def test_api_type_table_maps_each_api_to_its_runners(artifacts_text):
    rows = table_rows(h2_section(artifacts_text, "API types"))
    assert runner_problems(rows) == []


def synthetic_rows(runner_by_api: dict[str, str]) -> list[dict[str, str]]:
    return [
        {"API": api, "Contract artifact": "x", "Runner": runner}
        for api, runner in runner_by_api.items()
    ]


GOOD_RUNNERS = {
    "REST": "`OPEN_API_SCHEMA`",
    "Events": "`ASYNC_API_SCHEMA`",
    "gRPC": "`GRPC_PROTOBUF`",
    "GraphQL": "`GRAPHQL_SCHEMA`",
    "SOAP": "`SOAP_HTTP` or `SOAP_UI`",
}


def test_runner_check_accepts_the_expected_runners():
    assert runner_problems(synthetic_rows(GOOD_RUNNERS)) == []


def test_runner_check_fails_when_a_runner_row_is_missing():
    rows = synthetic_rows({k: v for k, v in GOOD_RUNNERS.items() if k != "gRPC"})
    assert runner_problems(rows) == ["missing API gRPC"]


def test_runner_check_fails_when_an_unexpected_api_row_is_added():
    rows = synthetic_rows({**GOOD_RUNNERS, "Thrift": "`THRIFT`"})
    assert runner_problems(rows) == ["unexpected API Thrift"]


def test_runner_check_fails_when_two_apis_swap_their_runners():
    swapped = {
        **GOOD_RUNNERS,
        "REST": GOOD_RUNNERS["Events"],
        "Events": GOOD_RUNNERS["REST"],
    }
    assert runner_problems(synthetic_rows(swapped)) == [
        "REST: runners ['ASYNC_API_SCHEMA'] differ from ['OPEN_API_SCHEMA']",
        "Events: runners ['OPEN_API_SCHEMA'] differ from ['ASYNC_API_SCHEMA']",
    ]


def test_other_tool_table_lists_each_tool_with_a_detect_signal(artifacts_text):
    rows = table_rows(h2_section(artifacts_text, "Other contract tools"))
    assert [row["Tool"] for row in rows] == EXPECTED_TOOLS
    assert [row["Tool"] for row in rows if not row["Detect signal"]] == []


@pytest.mark.parametrize("heading", list(EXPECTED_CONDITIONS))
def test_each_rule_section_hands_off_to_its_stop_conditions(artifacts_text, heading):
    section = h2_section(artifacts_text, heading)
    assert set(CONDITION_REF_PATTERN.findall(section)) == EXPECTED_CONDITIONS[heading]


def test_references_name_no_result_value(artifacts_text):
    assert RESULT_VALUE_PATTERN.findall(artifacts_text) == []


# contract-pin: schema-field: reason text of an uncovered operation
def test_examples_section_reports_an_operation_without_examples_as_uncovered(
    artifacts_text,
):
    section = h2_section(artifacts_text, "Examples")
    assert UNCOVERED_REASON_PATTERN.findall(section) == [UNCOVERED_REASON]


def test_redaction_table_covers_examples_project_values_causes_and_reports(
    artifacts_text,
):
    rows = table_rows(h2_section(artifacts_text, "Redaction"))
    assert [row["Where"] for row in rows] == REDACTION_PLACES
    assert [row["Where"] for row in rows if not row["Rule"]] == []


def test_redaction_rules_for_causes_and_reports_name_the_replacement_marker(
    artifacts_text,
):
    rows = table_rows(h2_section(artifacts_text, "Redaction"))
    markers = {
        row["Where"]: REDACTION_MARKER in CODE_SPAN_PATTERN.findall(row["Rule"])
        for row in rows
    }
    assert {place for place, named in markers.items() if named} == REDACTING_PLACES


def test_skill_directory_holds_no_credential_like_value():
    offenders = {
        path.name: CREDENTIAL_PATTERN.findall(path.read_text(encoding="utf-8"))
        for path in sorted(SKILL_DIR.rglob("*.md"))
    }
    assert {name: found for name, found in offenders.items() if found} == {}


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Bearer abcdef123456",
        "Authorization: Basic dXNlcjpwYXNzd29yZA==",
        # Built at runtime so secret scanners do not flag these source lines.
        "key " + "AKIA" + "ABCDEFGHIJKLMNOP",
        "api_key: " + "sk-live-12345",
        "-----BEGIN RSA PRIVATE KEY-----",
        "password=hunter2hunter2",
        "TOKEN = abcd1234",
    ],
)
def test_credential_scan_flags_a_credential_like_value(text):
    assert CREDENTIAL_PATTERN.findall(text) != []


@pytest.mark.parametrize(
    "text",
    [
        "Authorization: Bearer <redacted>",
        "password: <redacted>",
        "token=example-token",
        "a key, token, password, connection string, or auth header",
        "Replace each auth header, credential, and token with `<redacted>`.",
    ],
)
def test_credential_scan_ignores_a_placeholder_and_the_rule_text(text):
    assert CREDENTIAL_PATTERN.findall(text) == []


def test_skill_directory_sets_no_copilot_option_in_a_fenced_block():
    offenders = {
        path.name: copilot_settings_in_fences(path.read_text(encoding="utf-8"))
        for path in sorted(SKILL_DIR.rglob("*.md"))
    }
    assert {name: lines for name, lines in offenders.items() if lines} == {}


def test_skill_directory_enables_copilot_nowhere_in_any_file():
    offenders = {
        path.name: COPILOT_ENABLE_PATTERN.findall(path.read_text(encoding="utf-8"))
        for path in sorted(SKILL_DIR.rglob("*.md"))
    }
    assert {name: hits for name, hits in offenders.items() if hits} == {}


@pytest.mark.parametrize(
    "fence_info", ["bash", "", "yaml", "properties"], ids=lambda t: t or "untagged"
)
@pytest.mark.parametrize(
    "line",
    ["ai-copilot.enabled=true", "AI_COPILOT_ENABLED=true", "-Dai-copilot.enabled=true"],
)
def test_copilot_scan_flags_a_setting_in_any_fenced_block(fence_info, line):
    text = f"prose\n```{fence_info}\n{line}\n```\n"
    assert copilot_settings_in_fences(text) == [line]


def test_copilot_scan_ignores_prose_that_states_the_ban():
    text = (
        "The skill never sets `ai-copilot.enabled`.\n\n```bash\nmicrocks version\n```\n"
    )
    assert copilot_settings_in_fences(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Set ai-copilot.enabled = true in the config.",
        "ai_copilot_enabled: TRUE",
        "AI_COPILOT_ENABLED=true",
        "ai-copilot.openai.enabled: true",
    ],
)
def test_copilot_enable_scan_flags_an_assignment_in_prose_or_a_block(text):
    assert COPILOT_ENABLE_PATTERN.findall(text) != []


@pytest.mark.parametrize(
    "text",
    [
        "The skill never sets `ai-copilot.enabled`.",
        "ai-copilot.enabled=false",
        "Copilot is true by nature but unset: ai-copilot is off.",
    ],
)
def test_copilot_enable_scan_ignores_the_ban_sentence_and_a_false_value(text):
    assert COPILOT_ENABLE_PATTERN.findall(text) == []


def test_copilot_section_names_the_property_keys_and_their_prefix(artifacts_text):
    section = h2_section(artifacts_text, "AI Copilot")
    spans = [
        s for s in CODE_SPAN_PATTERN.findall(section) if s.startswith("ai-copilot")
    ]
    assert spans == COPILOT_SPANS


def test_uncovered_reason_extractor_reads_the_quoted_reason_only():
    sample = 'Report it as uncovered with the reason "no examples". Or "other".'
    assert UNCOVERED_REASON_PATTERN.findall(sample) == ["no examples"]
    assert UNCOVERED_REASON_PATTERN.findall('uncovered, reason "x"') == []


def test_result_value_scan_flags_a_result_value_in_code():
    sample = "The result is `blocked`. Also `contract-testing-result: not-run`."
    assert len(RESULT_VALUE_PATTERN.findall(sample)) == 2
    assert RESULT_VALUE_PATTERN.findall("A blocked run, and `blocked-by` x.") == []
