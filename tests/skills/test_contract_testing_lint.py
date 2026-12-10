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
from contract_testing_lint_evaluator import RULES, Finding, evaluate, pointer
from skill_doc_helpers import PLUGIN_ROOT, REPO_ROOT, table_rows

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
}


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
    assert documented_rule_names() == set(RULES) == ruleset_rule_names()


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


def lint(spectral: str, ruleset_dir: Path, fixture: str) -> list[tuple[str, str, str]]:
    """`(rule, location, message)` for each result of the shipped ruleset."""
    out = ruleset_dir / f"{fixture}.out.json"
    subprocess.run(
        [spectral, "lint", str(FIXTURES / fixture), "-f", "json", "--output", str(out)],
        cwd=ruleset_dir,
        capture_output=True,
        text=True,
        check=False,
        timeout=SPECTRAL_TIMEOUT_SECONDS,
    )
    return sorted(
        (r["code"], pointer(*map(str, r["path"])), r["message"])
        for r in json.loads(out.read_text(encoding="utf-8"))
    )


def evaluator_results(fixture: str) -> list[tuple[str, str, str]]:
    return sorted(
        (f.rule, f.location, f"{f.problem} Fix: {f.hint}")
        for found in evaluate(load(fixture)).values()
        for f in found
    )


@pytest.mark.parametrize(
    "fixture", ["compliant.json", *(v[0] for v in SEEDED_BAD.values())]
)
def test_the_shipped_ruleset_reports_what_the_evaluator_reports(
    spectral, ruleset_dir, fixture
):
    assert lint(spectral, ruleset_dir, fixture) == evaluator_results(fixture)
