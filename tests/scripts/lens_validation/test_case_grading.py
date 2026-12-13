"""The grading spec every arm shares: lens cases graded by finding constraints, verdict blocks converted."""

from __future__ import annotations

import copy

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


def grade(
    grading: case_grading.CaseGrading, issues: list[dict], status: str = "fail"
) -> list[str]:
    """Grade `issues` the way every arm's trial is graded: by the case's shared spec."""
    return grade_finding_ids(grading.spec, {"status": status, "issues": issues})


def max_findings_failures(
    grading: case_grading.CaseGrading, issues: list[dict], status: str = "fail"
) -> list[str]:
    """The `maxFindings` failures only: a clean case fails for these and nothing else."""
    return [
        fail
        for fail in grade(grading, issues, status)
        if fail.startswith("maxFindings")
    ]


def test_generalist_finding_in_its_own_words_matches_the_lens_case():
    grading = case_grading.grading_spec(LENS, LENS_CASE_ENTRY)

    assert grading.spec is LENS_CASE_ENTRY["agents"][LENS]
    assert not grading.expects_no_finding
    assert grade(grading, [ERROR_FINDING]) == []


def test_right_keywords_with_an_excluded_severity_is_a_miss():
    grading = case_grading.grading_spec(LENS, LENS_CASE_ENTRY)

    fails = grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}])

    assert any("lost-update" in fail for fail in fails)


def test_verdict_block_becomes_finding_constraints_without_the_lens_rule_id():
    grading = case_grading.grading_spec(LENS, VERDICT_ENTRY)

    assert not grading.expects_no_finding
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


def test_pass_verdict_is_a_clean_case_where_an_error_is_a_false_positive():
    grading = case_grading.grading_spec(
        LENS, {"agents": {LENS: {"expectedStatus": "pass"}}}
    )

    assert grading.expects_no_finding
    assert grade(grading, []) == []
    assert max_findings_failures(grading, [ERROR_FINDING]) == [
        "maxFindings: expected at most 0, got 1"
    ]


def test_verdict_block_with_no_keywords_cannot_be_derived():
    entry = {
        "fixture": "no-keywords",
        "agents": {
            LENS: {"expectedStatus": "fail", "severities": {"error": {"min": 1}}}
        },
    }

    with pytest.raises(UsageError, match="no-keywords"):
        case_grading.grading_spec(LENS, entry)


def test_a_finding_ids_block_with_no_expected_findings_is_a_clean_case():
    block = {**LENS_CASE_ENTRY["agents"][LENS], "expectedFindingIds": []}

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    assert grading.expects_no_finding
    assert max_findings_failures(grading, [ERROR_FINDING]) == [
        "maxFindings: expected at most 0, got 1"
    ]


def test_a_clean_block_overrides_its_own_caps_and_ignored_severities():
    block = {
        **LENS_CASE_ENTRY["agents"][LENS],
        "expectedFindingIds": [],
        "maxFindings": 5,
        "maxBySeverity": {"error": 5, "warning": 5, "suggestion": 0},
        "ignoreSeverities": ["error", "warning"],
    }

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    assert max_findings_failures(grading, [ERROR_FINDING]) == [
        "maxFindings: expected at most 0, got 1"
    ]
    assert max_findings_failures(
        grading, [{**ERROR_FINDING, "severity": "warning"}]
    ) == ["maxFindings: expected at most 0, got 1"]
    assert grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}]) == []
    assert grade(grading, []) == []


def test_a_clean_block_that_expects_status_pass_accepts_a_report_of_suggestions():
    block = {
        **LENS_CASE_ENTRY["agents"][LENS],
        "expectedFindingIds": [],
        "expectedStatus": "pass",
    }
    suggestion = {**ERROR_FINDING, "severity": "suggestion"}

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    assert grade(grading, [suggestion], status="warn") == []
    assert grade(grading, [], status="pass") == []
    assert max_findings_failures(grading, [ERROR_FINDING]) == [
        "maxFindings: expected at most 0, got 1"
    ]


@pytest.mark.parametrize(
    "severity", ["critical", "Warning", "high", None, ["warning"], {"level": "error"}]
)
def test_a_severity_the_contract_does_not_name_is_a_false_positive(severity):
    grading = case_grading.grading_spec(
        LENS, {"agents": {LENS: {"expectedStatus": "pass"}}}
    )
    finding = {**ERROR_FINDING, "severity": severity}

    assert max_findings_failures(grading, [finding]) == [
        "maxFindings: expected at most 0, got 1"
    ]


def test_a_clean_block_keeps_its_required_fields_and_is_not_modified():
    block = {
        **LENS_CASE_ENTRY["agents"][LENS],
        "expectedFindingIds": [],
        "maxFindings": 5,
        "ignoreSeverities": ["error"],
        "expectedStatus": "pass",
    }
    original = copy.deepcopy(block)

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    assert block == original
    assert grade_finding_ids(grading.spec, {"status": "pass"}) == [
        "requiredFields: the output lacks the 'issues' field its contract requires"
    ]


def test_a_finding_ids_block_with_expected_findings_is_not_clean():
    grading = case_grading.grading_spec(LENS, LENS_CASE_ENTRY)

    assert not grading.expects_no_finding


def test_a_suggestion_on_a_clean_case_is_not_a_false_positive():
    grading = case_grading.grading_spec(
        LENS, {"agents": {LENS: {"expectedStatus": "pass"}}}
    )

    assert grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}]) == []
    assert max_findings_failures(
        grading, [{**ERROR_FINDING, "severity": "warning"}]
    ) == ["maxFindings: expected at most 0, got 1"]
    suggestion = {**ERROR_FINDING, "severity": "suggestion"}
    assert max_findings_failures(grading, [suggestion, ERROR_FINDING]) == [
        "maxFindings: expected at most 0, got 1"
    ]


def test_keywords_spread_over_two_findings_do_not_match():
    entry = {
        "fixture": "two-keywords",
        "agents": {LENS: {"expectedStatus": "fail", "mustMention": ["lock", "race"]}},
    }
    grading = case_grading.grading_spec(LENS, entry)

    one_finding = {**ERROR_FINDING, "message": "A race: no lock guards the total."}
    split = [
        {**ERROR_FINDING, "message": "There is no lock."},
        {**ERROR_FINDING, "message": "This is a race."},
    ]

    assert grade(grading, [one_finding]) == []
    assert grade(grading, split) != []


def test_a_keyword_only_in_the_summary_does_not_match():
    grading = case_grading.grading_spec(LENS, VERDICT_ENTRY)

    fails = grade_finding_ids(
        grading.spec,
        {
            "status": "fail",
            "issues": [{**ERROR_FINDING, "message": "Names are unclear."}],
            "summary": "The total is updated without a lock.",
        },
    )

    assert fails != []


def test_a_block_graded_by_another_grader_is_refused():
    entry = {"fixture": "rubric-case", "agents": {LENS: {"grader": "rubric"}}}

    with pytest.raises(
        case_grading.UnconvertibleCaseError, match=r"rubric-case.*rubric"
    ):
        case_grading.grading_spec(LENS, entry)


def test_an_unconvertible_case_error_carries_its_reason_without_the_case_name():
    with pytest.raises(case_grading.UnconvertibleCaseError) as raised:
        case_grading.grading_spec(
            LENS,
            {"fixture": "no-keywords", "agents": {LENS: {"expectedStatus": "fail"}}},
        )

    assert "no-keywords" not in raised.value.reason
    assert "no-keywords" in str(raised.value)


def test_case_without_a_block_for_the_lens_is_refused():
    with pytest.raises(UsageError, match="other-case"):
        case_grading.grading_spec(LENS, {"fixture": "other-case", "agents": {}})
