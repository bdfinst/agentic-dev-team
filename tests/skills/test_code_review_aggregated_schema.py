"""Issue #834 — aggregated --json contract defines topFindings.

The documented aggregated schema had no topFindings array and no representation
for a finding surfaced by multiple agents, so the model invented a slash-joined
severity/agent string. Bless a defined consolidated view: severity stays a
single highest-severity enum; multi-agent attribution uses an explicit
agents: [] array. This validates the blessed fixture against that shape.
"""

from __future__ import annotations

import copy
import json
import sys

import pytest
from skill_doc_helpers import PLUGIN_ROOT

CODE_REVIEW_DIR = PLUGIN_ROOT / "skills" / "code-review"
sys.path.insert(0, str(CODE_REVIEW_DIR / "scripts"))

from validate_review_output import validate_escalations

FIXTURE = CODE_REVIEW_DIR / "examples" / "aggregated-sample.json"
OUTPUT_FORMAT = (CODE_REVIEW_DIR / "output-format.md").read_text(encoding="utf-8")

ALLOWED_TOP_LEVEL = {
    "overall",
    "timestamp",
    "targetFiles",
    "preFlightPassed",
    "agents",
    "totals",
    "tokenEstimate",
    "topFindings",
    "dispatchFailures",
    "escalations",
    "summary",
}
SEVERITY_ENUM = {"error", "warning", "suggestion"}


def _load():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_fixture_exists_and_is_valid_json():
    assert FIXTURE.is_file(), "aggregated-sample.json fixture must exist"
    _load()  # raises on invalid JSON


def test_top_level_keys_are_documented_subset():
    data = _load()
    extra = set(data) - ALLOWED_TOP_LEVEL
    assert not extra, f"undocumented top-level keys: {extra}"


def test_top_findings_severity_is_single_enum():
    data = _load()
    assert "topFindings" in data, "aggregated result must include topFindings"
    for item in data["topFindings"]:
        sev = item["severity"]
        assert sev in SEVERITY_ENUM, f"severity not a single enum: {sev!r}"
        assert "/" not in sev and "," not in sev, (
            f"severity must not be slash/comma-joined: {sev!r}"
        )


def test_top_findings_agents_is_list_of_single_tokens():
    data = _load()
    for item in data["topFindings"]:
        agents = item["agents"]
        assert isinstance(agents, list), "agents must be an array"
        assert agents, "agents array must not be empty"
        for a in agents:
            assert isinstance(a, str) and "/" not in a and "," not in a, (
                f"each agent must be a single-token string: {a!r}"
            )


def test_output_format_documents_every_fixture_schema_field():
    data = _load()
    fields = set(data) | {key for item in data["topFindings"] for key in item}
    assert {"topFindings", "agents"} <= fields
    undocumented = {f for f in fields if f'"{f}"' not in OUTPUT_FORMAT}
    assert not undocumented, f"output-format.md omits fixture fields: {undocumented}"


_ESCALATION = {
    "agentName": "arch-review",
    "signals": ["gate-failed-twice"],
    "startTier": "haiku",
    "dispatchTier": "sonnet",
}


def _with_escalations(entries):
    data = copy.deepcopy(_load())
    data["escalations"] = entries
    return data


def test_escalations_key_present_and_empty_when_none_fired():
    data = _load()
    assert data["escalations"] == []
    assert validate_escalations(data) == []


def test_escalations_key_missing_fails_validation():
    data = _load()
    del data["escalations"]
    assert validate_escalations(data) == ["escalations key missing"]


def test_escalation_accepts_a_complete_entry():
    assert validate_escalations(_with_escalations([_ESCALATION])) == []


def test_escalation_accepts_the_entries_documented_in_output_format():
    documented = [
        json.loads(line.strip())
        for line in OUTPUT_FORMAT.splitlines()
        if line.strip().startswith('{"agentName"') and '"startTier"' in line
    ]
    assert len(documented) == 2
    assert validate_escalations({"escalations": documented}) == []


@pytest.mark.parametrize("aggregate", [None, [], "text", 7])
def test_escalation_non_dict_aggregate_reports_missing_key(aggregate):
    assert validate_escalations(aggregate) == ["escalations key missing"]


@pytest.mark.parametrize("entries", [None, {}, "x", 3])
def test_escalation_non_array_value_fails_validation(entries):
    assert validate_escalations({"escalations": entries}) == [
        "escalations is not an array"
    ]


@pytest.mark.parametrize("entry", [None, "arch-review", 5, ["a"]])
def test_escalation_entry_that_is_not_an_object_fails_validation(entry):
    assert validate_escalations(_with_escalations([entry])) == [
        "escalations[0] is not an object"
    ]


@pytest.mark.parametrize("field", ["agentName", "startTier", "dispatchTier"])
@pytest.mark.parametrize("bad", [None, "", 3, ["haiku"]])
def test_escalation_string_field_wrong_type_or_empty_fails_validation(field, bad):
    entry = {**_ESCALATION, field: bad}
    assert validate_escalations(_with_escalations([entry])) == [
        f"escalations[0].{field} missing or not a string"
    ]


@pytest.mark.parametrize("field", ["agentName", "startTier", "dispatchTier"])
def test_escalation_missing_string_field_fails_validation(field):
    entry = {k: v for k, v in _ESCALATION.items() if k != field}
    assert validate_escalations(_with_escalations([entry])) == [
        f"escalations[0].{field} missing or not a string"
    ]


@pytest.mark.parametrize(
    "signals",
    [None, [], [""], "gate-failed-twice", ["gate-failed-twice", 2], [None]],
)
def test_escalation_signals_not_a_non_empty_list_of_ids_fails_validation(signals):
    entry = {**_ESCALATION, "signals": signals}
    assert validate_escalations(_with_escalations([entry])) == [
        "escalations[0].signals missing or not a list of ids"
    ]


def test_escalation_entry_with_equal_tiers_fails_validation():
    entry = {**_ESCALATION, "startTier": "sonnet", "dispatchTier": "sonnet"}
    assert validate_escalations(_with_escalations([entry])) == [
        "escalations[0] startTier equals dispatchTier"
    ]


def test_escalation_error_names_the_index_of_the_bad_entry():
    bad = {**_ESCALATION, "dispatchTier": ""}
    errors = validate_escalations(_with_escalations([_ESCALATION, bad]))
    assert errors == ["escalations[1].dispatchTier missing or not a string"]
