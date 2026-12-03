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


@pytest.mark.parametrize("messages", [(), ("issueCount: expected 1..2, got 0",)])
def test_a_failure_it_cannot_sort_counts_against_recall_and_verdict(messages):
    result = _graded(Outcome.GRADED_FAIL, *messages)

    assert trial_metrics(result) == TrialMetrics(False, False, False)


def test_kinds_by_message():
    assert (
        failure_kind("maxBySeverity.error: expected at most 1, got 2")
        is FailureKind.CAP_VIOLATION
    )
    assert failure_kind(
        "criterionResults: expected 'fail', but the answer has no JSON verdict"
    ) is (FailureKind.WRONG_VERDICT)
    assert failure_kind("unknown grader 'x'") is FailureKind.OTHER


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
        }
    },
}


def _kinds_from_real_grader(tmp_path, actual: dict) -> set[FailureKind]:
    (tmp_path / f"{STEM}.json").write_text(json.dumps(ENTRY))
    _, messages = grading.grade_trial(AGENT, STEM, actual, tmp_path)
    return {failure_kind(message) for message in messages}


def test_the_real_grader_reports_a_missed_finding_a_cap_and_a_verdict_in_kinds_it_sorts(
    tmp_path,
):
    actual = {"verdict": "pass", "issues": ["beta one", "beta two"]}

    assert _kinds_from_real_grader(tmp_path, actual) == {
        FailureKind.WRONG_VERDICT,
        FailureKind.MISSED_FINDING,
        FailureKind.CAP_VIOLATION,
    }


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
