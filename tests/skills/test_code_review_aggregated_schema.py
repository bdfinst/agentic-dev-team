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


def test_escalation_entry_names_signals_and_both_tiers():
    assert validate_escalations(_with_escalations([_ESCALATION])) == []


def test_escalation_entry_missing_a_tier_field_fails_validation():
    for field in ("startTier", "dispatchTier"):
        entry = {k: v for k, v in _ESCALATION.items() if k != field}
        errors = validate_escalations(_with_escalations([entry]))
        assert errors == [f"escalations[0].{field} missing or not a string"]


def test_escalation_entry_without_a_signal_fails_validation():
    for signals in (None, [], [""]):
        entry = {**_ESCALATION, "signals": signals}
        errors = validate_escalations(_with_escalations([entry]))
        assert errors == ["escalations[0].signals missing or not a list of ids"]


def test_escalation_entry_without_agent_name_fails_validation():
    entry = {k: v for k, v in _ESCALATION.items() if k != "agentName"}
    errors = validate_escalations(_with_escalations([entry]))
    assert errors == ["escalations[0].agentName missing or not a string"]
