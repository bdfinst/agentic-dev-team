"""The grading spec every arm shares: lens cases graded by finding constraints, verdict blocks converted."""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from eval_graders.finding_ids import grade_finding_ids
from lens_validation import case_grading
from lens_world import (
    LENS,
)
from model_effort.errors import UsageError

CASE_STEM = "lost-update-counter"
ERROR_FINDING = {
    "severity": "error",
    "file": "counter.py",
    "line": 12,
    "message": "Two threads bump the total without a lock, so increments are lost.",
}
LENS_CASE_ENTRY = {
    "fixture": CASE_STEM,
    "applicableAgents": [LENS],
    "agents": {
        LENS: {
            "grader": "finding_ids",
            "requiredFields": ["issues"],
            "findingFields": ["issues"],
            "expectedFindingIds": [
                {
                    "id": "lost-update",
                    "fields": ["issues"],
                    "anyOf": ["without a lock", "race"],
                    "severityAnyOf": ["error"],
                }
            ],
        }
    },
}


VERDICT_ENTRY = {
    "fixture": "lost-update-counter-verdict",
    "applicableAgents": [LENS],
    "agents": {
        LENS: {
            "expectedStatus": "fail",
            "issueCount": {"min": 1, "max": 1},
            "severities": {"error": {"min": 1, "max": 1}},
            "expectedFindings": [
                {"category": "concurrency.lost-update", "severity": "error"}
            ],
            "mustMention": ["lock"],
        }
    },
}


def grade(grading: case_grading.CaseGrading, issues: list[dict]) -> list[str]:
    """Grade `issues` the way every arm's trial is graded: by the case's shared spec."""
    return grade_finding_ids(grading.spec, {"status": "fail", "issues": issues})


def test_generalist_finding_in_its_own_words_matches_the_lens_case():
    grading = case_grading.grading_spec(LENS, LENS_CASE_ENTRY)

    assert grading.spec is LENS_CASE_ENTRY["agents"][LENS]
    assert not grading.clean
    assert grade(grading, [ERROR_FINDING]) == []


def test_right_keywords_with_an_excluded_severity_is_a_miss():
    grading = case_grading.grading_spec(LENS, LENS_CASE_ENTRY)

    fails = grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}])

    assert any("lost-update" in fail for fail in fails)


def test_verdict_block_becomes_finding_constraints_without_the_lens_rule_id():
    grading = case_grading.grading_spec(LENS, VERDICT_ENTRY)

    assert not grading.clean
    [expected] = grading.spec["expectedFindingIds"]
    assert expected["allOf"] == ["lock"]
    assert expected["severityAnyOf"] == ["error"]
    assert "concurrency.lost-update" not in str(grading.spec)


def test_generalist_finding_in_its_own_words_matches_a_converted_verdict_case():
    grading = case_grading.grading_spec(LENS, VERDICT_ENTRY)

    assert grade(grading, [ERROR_FINDING]) == []
    assert grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}]) != []
    assert grade(grading, [{**ERROR_FINDING, "message": "Names are unclear."}]) != []


def test_severities_with_a_required_count_stand_in_when_no_findings_are_listed():
    block = {
        "expectedStatus": "warn",
        "severities": {"error": {"min": 0, "max": 1}, "warning": {"min": 1}},
        "mustMention": ["lock"],
    }

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    assert grading.spec["expectedFindingIds"][0]["severityAnyOf"] == ["warning"]


def test_keywords_alone_leave_the_severity_unconstrained():
    block = {"expectedStatus": "fail", "mustMention": ["lock"]}

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    [expected] = grading.spec["expectedFindingIds"]
    assert "severityAnyOf" not in expected
    assert grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}]) == []


def test_pass_verdict_is_a_clean_case_where_any_finding_is_a_false_positive():
    grading = case_grading.grading_spec(
        LENS, {"agents": {LENS: {"expectedStatus": "pass"}}}
    )

    assert grading.clean
    assert grade(grading, []) == []
    assert grade(grading, [ERROR_FINDING]) != []


def test_verdict_block_with_no_keywords_cannot_be_derived():
    entry = {
        "fixture": "no-keywords",
        "agents": {
            LENS: {"expectedStatus": "fail", "severities": {"error": {"min": 1}}}
        },
    }

    with pytest.raises(UsageError, match="no-keywords"):
        case_grading.grading_spec(LENS, entry)


def test_case_without_a_block_for_the_lens_is_refused():
    with pytest.raises(UsageError, match="other-case"):
        case_grading.grading_spec(LENS, {"fixture": "other-case", "agents": {}})
