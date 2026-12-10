"""The REST lint rules of the contract-testing skill.

`references/rest/lint-rules.md` defines each rule and holds the ruleset that the
skill writes to the user's repo. These tests show that:

- a reference evaluator passes a compliant spec with every rule evaluated, and
  fails each seeded-bad spec on exactly its own rule, with the rule name, the
  spec location and one specific fix hint;
- each rule's check can fail: a rule broken to never fire, or to always fire,
  makes the matching test fail;
- the documented rules, the evaluator and the shipped ruleset name the same
  rules; and
- the shipped ruleset, run by the real linter, reports the same findings as the
  evaluator on every fixture.

The real-linter test skips when the linter is absent and `CI` is unset. With
`CI` set and the linter absent, it fails.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from contract_testing_lint_evaluator import (
    EXCEPTION_KEY,
    HONORED_EXCEPTION_RULE,
    RULES,
    Finding,
    HonoredException,
    evaluate,
    honored_exceptions,
    pointer,
    schema_name,
)
from skill_doc_helpers import PLUGIN_ROOT, REPO_ROOT, h2_section, table_rows

LINT_RULES = (
    PLUGIN_ROOT
    / "skills"
    / "contract-testing"
    / "references"
    / "rest"
    / "lint-rules.md"
)
FIXTURES = (
    REPO_ROOT / "tests" / "skills" / "fixtures" / "contract_testing" / "rest-lint"
)
SPECTRAL_TIMEOUT_SECONDS = 120

# Each rule, the fixture that breaks only that rule, the locations of its
# findings, and the keyword its fix hint must name.
SEEDED_BAD = {
    "response-schemas-closed": (
        "response-schemas-closed.json",
        [
            "#/components/schemas/Order",
            "#/components/schemas/Order/properties/shipping",
        ],
        "additionalProperties: false",
    ),
    "required-fields-listed": (
        "required-fields-listed.json",
        ["#/components/schemas/NewOrder"],
        "required list",
    ),
    "optional-fields-state-nullable": (
        "optional-fields-state-nullable.json",
        ["#/components/schemas/Order/properties/note"],
        "nullable: true or nullable: false to note",
    ),
    "operations-list-error-responses": (
        "operations-list-error-responses.json",
        [pointer("paths", "/orders/{id}", "get", "responses")],
        "4xx or default response",
    ),
    "operation-bodies-have-examples": (
        "operation-bodies-have-examples.json",
        [
            pointer(
                "paths", "/orders", "post", "requestBody", "content", "application/json"
            )
        ],
        "examples entry",
    ),
    "request-schemas-stay-open": (
        "closed-request-no-exception.json",
        ["#/components/schemas/NewOrder"],
        "remove additionalProperties: false",
    ),
}
REASON = "The payment partner requires strict request validation."
NEW_ORDER = "#/components/schemas/NewOrder"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def assert_compliant_spec_passes(rules) -> None:
    results = evaluate(load("compliant.json"), rules)
    assert results.keys() == RULES.keys()
    failing = {rule: found for rule, found in results.items() if found}
    assert failing == {}


def assert_seeded_bad_spec_fails_only_its_rule(rule: str, rules) -> None:
    fixture, locations, keyword = SEEDED_BAD[rule]
    results = evaluate(load(fixture), rules)
    assert {
        r: [f.location for f in found] for r, found in results.items() if found
    } == {rule: sorted(locations)}
    for finding in results[rule]:
        message = finding.render()
        assert "\n" not in message
        assert message.count("Fix:") == 1
        assert keyword in finding.hint


@pytest.mark.parametrize("rule", RULES)
def test_a_compliant_spec_passes_every_rule(rule):
    findings = RULES[rule](load("compliant.json"))
    assert findings == []


def test_every_rule_is_evaluated_on_a_compliant_spec():
    assert_compliant_spec_passes(RULES)


@pytest.mark.parametrize("rule", RULES)
def test_each_seeded_bad_spec_fails_exactly_its_rule(rule):
    assert_seeded_bad_spec_fails_only_its_rule(rule, RULES)


def test_a_finding_reads_rule_location_problem_and_one_fix_hint():
    (finding,) = evaluate(load("required-fields-listed.json"))["required-fields-listed"]
    assert finding.render() == (
        "required-fields-listed #/components/schemas/NewOrder "
        "Object schema lists no required fields. "
        "Fix: add a required list that names each field that is always present."
    )


def test_a_server_error_response_does_not_count_as_an_error_response():
    doc = load("operations-list-error-responses.json")
    statuses = doc["paths"]["/orders/{id}"]["get"]["responses"].keys()
    assert "500" in statuses
    assert evaluate(doc)["operations-list-error-responses"] != []


def test_an_error_range_response_counts_as_an_error_response():
    doc = load("operations-list-error-responses.json")
    responses = doc["paths"]["/orders/{id}"]["get"]["responses"]
    responses["4XX"] = responses.pop("500")
    assert evaluate(doc)["operations-list-error-responses"] == []


def never_fires(_doc: dict) -> list[Finding]:
    return []


def always_fires(_doc: dict) -> list[Finding]:
    return [Finding("mutant", "#/", "Mutant.", "Mutant.")]


@pytest.mark.parametrize("rule", RULES)
def test_a_rule_that_never_fires_fails_its_seeded_bad_test(rule):
    mutant = {**RULES, rule: never_fires}
    with pytest.raises(AssertionError):
        assert_seeded_bad_spec_fails_only_its_rule(rule, mutant)


@pytest.mark.parametrize("rule", RULES)
def test_a_rule_that_always_fires_fails_the_compliant_test(rule):
    mutant = {**RULES, rule: always_fires}
    with pytest.raises(AssertionError):
        assert_compliant_spec_passes(mutant)


@pytest.mark.parametrize("rule", RULES)
def test_a_rule_that_fires_on_another_rules_fixture_fails_that_test(rule):
    other = next(name for name in RULES if name != rule)
    mutant = {**RULES, other: always_fires}
    with pytest.raises(AssertionError):
        assert_seeded_bad_spec_fails_only_its_rule(rule, mutant)


# The strict-request exception (P-6).


def new_order(doc: dict) -> dict:
    return doc["components"]["schemas"]["NewOrder"]


def with_exception(exception) -> dict:
    doc = load("closed-request-no-exception.json")
    new_order(doc)[EXCEPTION_KEY] = exception
    return doc


def failing(doc: dict) -> dict[str, list[str]]:
    return {
        r: [f.location for f in found] for r, found in evaluate(doc).items() if found
    }


def test_a_recorded_exception_passes_the_strict_request_rule_and_is_listed():
    doc = load("closed-request-with-exception.json")
    assert failing(doc) == {}
    assert honored_exceptions(doc) == [HonoredException("NewOrder", NEW_ORDER, REASON)]


def test_a_closed_request_schema_without_the_exception_lists_no_exception():
    assert honored_exceptions(load("closed-request-no-exception.json")) == []


@pytest.mark.parametrize(
    "exception",
    [{"reason": ""}, {"reason": "   "}, {}, {"reason": 7}, True, "legacy client"],
    ids=["empty", "blank", "no-reason", "not-a-string", "not-an-object", "bare-string"],
)
def test_an_exception_without_a_usable_reason_fails_the_strict_request_rule(exception):
    doc = with_exception(exception)
    assert failing(doc) == {"request-schemas-stay-open": [NEW_ORDER]}
    assert honored_exceptions(doc) == []


def test_an_exception_without_a_reason_names_the_reason_in_its_fix_hint():
    doc = load("exception-without-reason.json")
    (finding,) = evaluate(doc)["request-schemas-stay-open"]
    assert finding.render() == (
        f"request-schemas-stay-open {NEW_ORDER} "
        "Reject-unknown-fields exception has no reason. "
        f"Fix: add a non-empty reason string to {EXCEPTION_KEY}."
    )


def test_the_exception_covers_only_the_strict_request_rule():
    doc = load("exception-plus-open-response.json")
    assert failing(doc) == {"response-schemas-closed": ["#/components/schemas/Error"]}
    assert honored_exceptions(doc) == [HonoredException("NewOrder", NEW_ORDER, REASON)]


def test_an_exception_on_an_open_request_schema_is_not_listed():
    doc = load("compliant.json")
    new_order(doc)[EXCEPTION_KEY] = {"reason": REASON}
    assert failing(doc) == {}
    assert honored_exceptions(doc) == []


def test_an_exception_on_a_response_schema_is_not_listed():
    doc = load("compliant.json")
    doc["components"]["schemas"]["Error"][EXCEPTION_KEY] = {"reason": REASON}
    assert failing(doc) == {}
    assert honored_exceptions(doc) == []


@pytest.mark.parametrize(
    ("location", "name"),
    [
        ("#/components/schemas/NewOrder", "NewOrder"),
        ("#/components/schemas/New~1Order", "New/Order"),
        (
            "#/components/schemas/NewOrder/properties/address",
            "#/components/schemas/NewOrder/properties/address",
        ),
        (
            "#/paths/~1orders/post/requestBody/content/application~1json/schema",
            "#/paths/~1orders/post/requestBody/content/application~1json/schema",
        ),
    ],
)
def test_the_schema_name_is_the_component_name_or_else_the_location(location, name):
    assert schema_name(location) == name


def test_an_exception_on_a_nested_closed_request_schema_is_listed_by_location():
    doc = load("compliant.json")
    address = {
        "type": "object",
        "required": ["city"],
        "additionalProperties": False,
        EXCEPTION_KEY: {"reason": REASON},
        "properties": {"city": {"type": "string"}},
    }
    new_order(doc)["properties"]["address"] = {**address, "nullable": False}
    location = f"{NEW_ORDER}/properties/address"
    assert failing(doc) == {}
    assert honored_exceptions(doc) == [HonoredException(location, location, REASON)]


def test_the_spec_lint_row_names_the_requirements_of_the_rules():
    profile = (
        PLUGIN_ROOT
        / "skills"
        / "contract-testing"
        / "references"
        / "profiles"
        / "rest.md"
    ).read_text(encoding="utf-8")
    (lint_row,) = [
        row
        for row in table_rows(h2_section(profile, "Test types"))
        if row["Test type"] == "Spec lint"
    ]
    row_ids = {i.strip() for i in lint_row["Requirements"].split(",")}
    rule_rows = table_rows(h2_section(DOC_TEXT, "Rules"))
    assert row_ids == {row["Requirement"] for row in rule_rows}


# The documented rules and the shipped ruleset.

DOC_TEXT = LINT_RULES.read_text(encoding="utf-8")
FENCE = re.compile(r'^```(\w+) title="([^"]+)"\n(.*?)^```$', re.MULTILINE | re.DOTALL)
RULE_KEY = re.compile(r"^  ([a-z0-9-]+):$", re.MULTILINE)


def shipped_files() -> dict[str, str]:
    """The files the skill writes to the user's repo, by relative path."""
    return {title: body for _lang, title, body in FENCE.findall(DOC_TEXT)}


def documented_rule_names() -> set[str]:
    return {
        row["Rule"].strip("`")
        for row in table_rows(DOC_TEXT[DOC_TEXT.index("## Rules") :])
    }


def ruleset_rule_names() -> set[str]:
    ruleset = shipped_files()[".spectral.yaml"]
    return set(RULE_KEY.findall(ruleset[ruleset.index("\nrules:") :]))


def test_the_documented_rules_the_evaluator_and_the_ruleset_name_the_same_rules():
    assert (
        documented_rule_names()
        == set(RULES)
        == ruleset_rule_names() - {HONORED_EXCEPTION_RULE}
    )


def honored_exception_row() -> dict[str, str]:
    (row,) = table_rows(h2_section(DOC_TEXT, "Honored exceptions"))
    return row


def test_the_honored_exception_rule_is_documented_and_shipped_as_info_only():
    row = honored_exception_row()
    assert row["Rule"].strip("`") == HONORED_EXCEPTION_RULE
    assert row["Severity"] == "info"
    assert HONORED_EXCEPTION_RULE in ruleset_rule_names()
    assert re.search(
        rf"{HONORED_EXCEPTION_RULE}:.*?severity: info",
        shipped_files()[".spectral.yaml"],
        re.DOTALL,
    )


def test_the_documented_honored_exception_message_is_the_one_the_evaluator_reports():
    (exception,) = honored_exceptions(load("closed-request-with-exception.json"))
    documented = honored_exception_row()["Message"].strip("`")
    assert exception.message == documented.replace("<reason>", REASON)


def test_the_documented_exception_fix_hints_are_the_ones_the_evaluator_reports():
    reported = {
        f.hint
        for fixture in (
            "closed-request-no-exception.json",
            "exception-without-reason.json",
        )
        for f in evaluate(load(fixture))["request-schemas-stay-open"]
    }
    rows = table_rows(h2_section(DOC_TEXT, "Strict-request exception"))
    documented = {
        row["Fix hint"].strip("`") for row in rows if row["Fix hint"] != "None"
    }
    assert documented == reported


def test_each_documented_fix_hint_is_the_one_the_evaluator_reports():
    hints = {
        row["Rule"].strip("`"): row["Fix hint"].strip("`")
        for row in table_rows(DOC_TEXT[DOC_TEXT.index("## Rules") :])
    }
    for rule, (fixture, _locations, _keyword) in SEEDED_BAD.items():
        for finding in evaluate(load(fixture))[rule]:
            field = finding.location.rsplit("/", 1)[-1]
            documented = hints[rule].replace("<name>", field)
            assert finding.hint == documented


# The shipped ruleset, run by the real linter.


def find_spectral() -> str | None:
    local = REPO_ROOT / "node_modules" / ".bin" / "spectral"
    return shutil.which("spectral") or (str(local) if local.exists() else None)


@pytest.fixture(scope="module")
def spectral() -> str:
    binary = find_spectral()
    if binary is None:
        if os.environ.get("CI"):
            pytest.fail("spectral is not installed, and CI requires it")
        pytest.skip("spectral is not installed")
    return binary


@pytest.fixture(scope="module")
def ruleset_dir(tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("rest-lint-ruleset")
    for relative, body in shipped_files().items():
        target = directory / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return directory


def lint(spectral: str, ruleset_dir: Path, fixture: Path) -> list[dict]:
    """The results of the shipped ruleset for the spec file `fixture`."""
    out = ruleset_dir / f"{fixture.name}.out.json"
    subprocess.run(
        [spectral, "lint", str(fixture), "-f", "json", "--output", str(out)],
        cwd=ruleset_dir,
        capture_output=True,
        text=True,
        check=False,
        timeout=SPECTRAL_TIMEOUT_SECONDS,
    )
    return json.loads(out.read_text(encoding="utf-8"))


INFO = 2


def spectral_failures(results: list[dict]) -> list[tuple[str, str, str]]:
    """`(rule, location, message)` for each result that is not info."""
    return sorted(
        (r["code"], pointer(*map(str, r["path"])), r["message"])
        for r in results
        if r["severity"] != INFO
    )


def spectral_exceptions(results: list[dict]) -> list[tuple[str, str, str]]:
    return sorted(
        (r["code"], pointer(*map(str, r["path"])), r["message"])
        for r in results
        if r["severity"] == INFO
    )


def evaluator_results(doc: dict) -> list[tuple[str, str, str]]:
    return sorted(
        (f.rule, f.location, f"{f.problem} Fix: {f.hint}")
        for found in evaluate(doc).values()
        for f in found
    )


def evaluator_exceptions(doc: dict) -> list[tuple[str, str, str]]:
    return sorted(
        (HONORED_EXCEPTION_RULE, e.location, e.message) for e in honored_exceptions(doc)
    )


EXCEPTION_FIXTURES = [
    "closed-request-with-exception.json",
    "exception-without-reason.json",
    "exception-plus-open-response.json",
]
MANY_VIOLATIONS = "many-violations.json"


@pytest.mark.parametrize(
    "fixture",
    [
        "compliant.json",
        *(v[0] for v in SEEDED_BAD.values()),
        *EXCEPTION_FIXTURES,
        MANY_VIOLATIONS,
    ],
)
def test_the_shipped_ruleset_reports_what_the_evaluator_reports(
    spectral, ruleset_dir, fixture
):
    results = lint(spectral, ruleset_dir, FIXTURES / fixture)
    assert spectral_failures(results) == evaluator_results(load(fixture))
    assert spectral_exceptions(results) == evaluator_exceptions(load(fixture))
    reported_names = [
        schema_name(location) for _, location, _ in spectral_exceptions(results)
    ]
    assert reported_names == [e.schema for e in honored_exceptions(load(fixture))]


@pytest.mark.parametrize(
    "exception",
    [{"reason": "   "}, {}, {"reason": 7}, True],
    ids=["blank", "no-reason", "not-a-string", "not-an-object"],
)
def test_the_shipped_ruleset_rejects_every_exception_the_evaluator_rejects(
    spectral, ruleset_dir, exception
):
    doc = with_exception(exception)
    spec = ruleset_dir / "unusable-exception.json"
    spec.write_text(json.dumps(doc), encoding="utf-8")
    results = lint(spectral, ruleset_dir, spec)
    assert spectral_failures(results) == evaluator_results(doc) != []
    assert spectral_exceptions(results) == []
