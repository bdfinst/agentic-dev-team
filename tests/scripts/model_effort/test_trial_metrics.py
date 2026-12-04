"""Sorting a graded trial into recall, verdict accuracy and noise (model_effort.trial_metrics)."""

from __future__ import annotations

import dataclasses
import json

import ab_harness_path  # noqa: F401  (puts the harness on sys.path first)
import pytest
from ab_results import trial_result
from model_effort import grading
from model_effort.outcome import Outcome
from model_effort.trial_metrics import (
    FailureKind,
    TrialMetrics,
    failure_kind,
    trial_metrics,
)

from _repo_root import REPO_ROOT

EVIDENCE_RUN = (
    REPO_ROOT
    / "evals/model-effort/runs/20261115T012930Z-spec-reviewer-haiku-high-5204.json"
)
AGENT = "scout"
STEM = "planted"


def _graded(outcome: Outcome, *messages: str):
    return dataclasses.replace(trial_result(outcome), grader_messages=messages)


def test_a_passing_trial_met_every_metric():
    assert trial_metrics(trial_result(Outcome.PASS)) == TrialMetrics(True, True, False)


@pytest.mark.parametrize(
    "outcome",
    [
        Outcome.TIMEOUT,
        Outcome.CLI_ERROR,
        Outcome.TOOL_VIOLATION,
        Outcome.PARSE_FAILURE,
        Outcome.JUDGE_ERROR,
    ],
)
def test_a_trial_with_no_graded_answer_has_no_metrics(outcome):
    assert trial_metrics(trial_result(outcome)) is None


def test_a_trial_over_the_cap_only_still_met_recall_and_verdict():
    result = _graded(Outcome.GRADED_FAIL, "maxFindings: expected at most 7, got 8")

    assert trial_metrics(result) == TrialMetrics(True, True, True)


def test_a_missed_finding_fails_recall_not_verdict():
    result = _graded(
        Outcome.GRADED_FAIL, "expectedFindingIds: no finding matches 'a' (keywords [])"
    )

    assert trial_metrics(result) == TrialMetrics(False, True, False)


def test_a_wrong_verdict_fails_verdict_and_recall():
    result = _graded(Outcome.GRADED_FAIL, "status: expected 'fail', got 'pass'")

    assert trial_metrics(result) == TrialMetrics(False, False, False)


@pytest.mark.parametrize("messages", [(), ("issueCount: expected 1-2, got 0",)])
def test_a_failure_it_cannot_sort_counts_against_recall_and_verdict(messages):
    result = _graded(Outcome.GRADED_FAIL, *messages)

    assert trial_metrics(result) == TrialMetrics(False, False, False)


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        ("maxFindings: expected at most 7, got 8", FailureKind.CAP_VIOLATION),
        ("maxBySeverity.error: expected at most 1, got 2", FailureKind.CAP_VIOLATION),
        (
            "expectedFindingIds: no finding matches 'a' (keywords [])",
            FailureKind.MISSED_FINDING,
        ),
        ("status: expected 'fail', got 'pass'", FailureKind.WRONG_VERDICT),
        (
            "status: expected 'pass', but the answer has no JSON verdict",
            FailureKind.WRONG_VERDICT,
        ),
        ("issueCount: expected 1-3, got 0", FailureKind.OTHER),
        ("expectedFindings: expected ['a'], got []", FailureKind.OTHER),
        ("unknown grader 'x'", FailureKind.OTHER),
    ],
)
def test_failure_kind_by_message(message, kind):
    assert failure_kind(message) is kind


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        (
            (
                "maxFindings: expected at most 1, got 2",
                "issueCount: expected 1-3, got 0",
            ),
            (False, False, True),
        ),
        (
            (
                "maxFindings: expected at most 1, got 2",
                "status: expected 'fail', got 'pass'",
            ),
            (False, False, True),
        ),
        (
            (
                "expectedFindingIds: no finding matches 'a' (keywords [])",
                "maxFindings: expected at most 1, got 2",
            ),
            (False, True, True),
        ),
    ],
)
def test_a_cap_violation_is_recorded_alongside_whatever_else_failed(messages, expected):
    assert trial_metrics(_graded(Outcome.GRADED_FAIL, *messages)) == TrialMetrics(
        *expected
    )


# --- the sorting holds against the real grader's messages ---------------------

ENTRY = {
    "fixture": STEM,
    "applicableAgents": [AGENT],
    "agents": {
        AGENT: {
            "grader": "finding_ids",
            "statusField": "verdict",
            "expectedStatus": "fail",
            "findingFields": ["issues"],
            "expectedFindingIds": [{"id": "alpha", "anyOf": ["alpha"]}],
            "maxFindings": 1,
            "maxBySeverity": {"error": 0},
        }
    },
}

VERDICT_ENTRY = {
    "fixture": STEM,
    "applicableAgents": [AGENT],
    "agents": {
        AGENT: {"grader": "verdict", "expectedStatus": "fail", "issueCount": {"min": 1}}
    },
}


def _kinds_from_real_grader(tmp_path, actual: dict, entry=ENTRY) -> set[FailureKind]:
    (tmp_path / f"{STEM}.json").write_text(json.dumps(entry))
    _, messages = grading.grade_trial(AGENT, STEM, actual, tmp_path)
    return {failure_kind(message) for message in messages}


def test_the_real_grader_reports_a_missed_finding_a_cap_and_a_verdict_in_kinds_it_sorts(
    tmp_path,
):
    actual = {
        "verdict": "pass",
        "issues": [{"severity": "error", "text": "beta"}, "beta two"],
    }

    assert _kinds_from_real_grader(tmp_path, actual) == {
        FailureKind.WRONG_VERDICT,
        FailureKind.MISSED_FINDING,
        FailureKind.CAP_VIOLATION,
    }


def test_the_verdict_grader_reports_a_missed_finding_as_a_wrong_status(tmp_path):
    actual = {"status": "pass", "issues": []}

    kinds = _kinds_from_real_grader(tmp_path, actual, VERDICT_ENTRY)

    assert kinds == {FailureKind.WRONG_VERDICT, FailureKind.OTHER}


def test_the_real_grader_reports_only_the_cap_when_every_finding_is_found(tmp_path):
    actual = {"verdict": "fail", "issues": ["alpha one", "alpha two"]}

    assert _kinds_from_real_grader(tmp_path, actual) == {FailureKind.CAP_VIOLATION}


# --- the recorded evidence run -------------------------------------------------


def _recorded_trial(trial: dict):
    return dataclasses.replace(
        trial_result(Outcome(trial["outcome"])),
        grader_messages=tuple(trial["grader_messages"]),
    )


def test_the_spec_reviewer_run_found_every_planted_defect_in_every_arm():
    run = json.loads(EVIDENCE_RUN.read_text())

    rescored = {}
    for arm in run["arms"]:
        metrics = [
            trial_metrics(_recorded_trial(trial))
            for fixture in arm["fixtures"]
            if not fixture["expected_clean"]
            for trial in fixture["trials"]
        ]
        rescored[arm["label"]] = (sum(m.recall_met for m in metrics), len(metrics))

    assert rescored == {
        "baseline": (10, 10),
        "step-down": (10, 10),
        "step-up": (10, 10),
    }


def test_a_result_carries_its_own_metrics_over_what_its_capped_messages_would_say():
    # The stored messages hold only a cap message (the rest were cut); the carried
    # metrics, sorted from the full messages, also record the missed finding.
    carried = TrialMetrics(recall_met=False, verdict_correct=True, cap_violated=True)
    result = dataclasses.replace(
        _graded(Outcome.GRADED_FAIL, "maxFindings: expected at most 1, got 2"),
        metrics=carried,
    )

    assert trial_metrics(result) is carried
