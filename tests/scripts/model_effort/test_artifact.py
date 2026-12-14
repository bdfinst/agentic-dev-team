"""Artifact assembly (model_effort.artifact)."""

from __future__ import annotations

import dataclasses

import pytest
from ab_constants import ARM_ESTIMATE
from ab_results import (
    READ_ONLY_PROFILE,
    arm_run_of,
    built_arm,
    flat_run_estimate,
    run_metadata,
    trial_result,
)
from model_effort import artifact, artifact_merge, artifact_read, tools
from model_effort.arm import BASELINE_LABEL, CANDIDATE_LABEL
from model_effort.grader_config import DEFAULT_GRADING
from model_effort.outcome import Outcome
from model_effort.run_status import AbortReason


class TestArtifactStatus:
    def test_run_without_an_abort_reason_is_complete(self):
        built = artifact.build_artifact(
            run_metadata(), [], flat_run_estimate(), READ_ONLY_PROFILE, None
        )

        assert (built["status"], built["abort_reason"]) == ("complete", None)

    @pytest.mark.parametrize(
        "reason", list(AbortReason), ids=lambda reason: reason.value
    )
    def test_run_with_an_abort_reason_is_incomplete_and_names_it(self, reason):
        built = artifact.build_artifact(
            run_metadata(), [], flat_run_estimate(), READ_ONLY_PROFILE, reason
        )

        assert (built["status"], built["abort_reason"]) == ("incomplete", reason.value)

    def test_abort_reasons_use_the_contract_strings(self):
        assert [reason.value for reason in AbortReason] == [
            "max-cost",
            "spend-ceiling",
            "infra-failure",
            "interrupt",
            "harness-error",
        ]


class TestArtifactTools:
    def test_both_arms_record_the_plans_one_tool_profile(self):
        profile = tools.ToolProfile(
            enabled_tools=("Read", "Grep"),
            withheld_tools=("WebFetch",),
            refused_tools=(),
        )
        runs = [
            arm_run_of(BASELINE_LABEL, [trial_result(Outcome.PASS)]),
            arm_run_of(CANDIDATE_LABEL, [trial_result(Outcome.PASS)]),
        ]

        built = artifact.build_artifact(
            run_metadata(), runs, flat_run_estimate(), profile, None
        )

        assert [
            (arm["tools_enabled"], arm["tools_withheld"]) for arm in built["arms"]
        ] == [(["Read", "Grep"], ["WebFetch"])] * 2


class TestArtifactSessionConfig:
    def test_arm_session_config_comes_from_its_first_trial_with_an_init_event(self):
        first = {"model": "first"}
        arm = built_arm(
            [
                trial_result(Outcome.CLI_ERROR),
                trial_result(Outcome.PASS, session_config=first),
                trial_result(Outcome.PASS, session_config={"model": "later"}),
            ]
        )

        assert arm["session_config"] == first

    def test_arm_without_any_init_event_has_null_session_config(self):
        assert built_arm([trial_result(Outcome.CLI_ERROR)])["session_config"] is None

    def test_run_level_session_config_is_the_baseline_arms_whatever_the_arm_order(
        self,
    ):
        baseline = arm_run_of(
            BASELINE_LABEL,
            [trial_result(Outcome.PASS, session_config={"model": "base"})],
        )
        candidate = arm_run_of(
            CANDIDATE_LABEL,
            [trial_result(Outcome.PASS, session_config={"model": "cand"})],
        )

        built = artifact.build_artifact(
            run_metadata(),
            [candidate, baseline],
            flat_run_estimate(),
            READ_ONLY_PROFILE,
            None,
        )

        assert built["session_config"] == {"model": "base"}


def _timed_out(**kwargs):
    return dataclasses.replace(
        trial_result(Outcome.TIMEOUT, **kwargs), error="trial exceeded the time limit"
    )


def _built(label, results, expected_clean=False):
    return artifact.build_artifact(
        run_metadata(),
        [arm_run_of(label, results, expected_clean=expected_clean)],
        flat_run_estimate(len(results)),
        READ_ONLY_PROFILE,
        None,
    )


class TestReadArms:
    def test_an_arm_reads_back_its_charged_spend_and_its_finished_outcomes_in_run_order(
        self,
    ):
        built = _built(
            CANDIDATE_LABEL,
            [
                trial_result(Outcome.GRADED_FAIL, cost=0.5),
                _timed_out(cost=0.0, cost_reported=False),
                trial_result(Outcome.PASS, cost=0.25),
            ],
        )

        [arm] = artifact_read.read_artifact(built).arms

        # The two reported costs, plus the arm's flat per-trial estimate for the timeout that reported none.
        assert arm.charged_usd == pytest.approx(0.5 + 0.25 + ARM_ESTIMATE)
        assert arm.finished_outcomes == (Outcome.GRADED_FAIL, Outcome.PASS)

    def test_a_run_reads_back_which_cases_expect_no_finding(self):
        clean = _built(
            CANDIDATE_LABEL, [trial_result(Outcome.PASS)], expected_clean=True
        )
        finding = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS)])

        assert artifact_read.read_artifact(clean).clean_cases == frozenset({"f"})
        assert artifact_read.read_artifact(finding).clean_cases == frozenset()

    def test_an_arm_with_no_totals_is_charged_nothing(self):
        built = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS, cost=0.5)])
        built["arms"][0]["totals"] = None

        [arm] = artifact_read.read_artifact(built).arms

        assert arm.charged_usd == 0.0

    @pytest.mark.parametrize("key", ["created", "git_sha"])
    def test_a_run_lacking_a_key_a_resumed_run_joins_is_refused(self, key):
        built = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS)])
        del built[key]

        with pytest.raises(KeyError, match=key):
            artifact_read.read_artifact(built)

    @pytest.mark.parametrize("key", ["model_id_note", "estimated_cost_usd"])
    def test_an_arm_lacking_a_key_a_resumed_run_joins_is_refused(self, key):
        built = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS)])
        del built["arms"][0][key]

        with pytest.raises(KeyError, match=key):
            artifact_read.read_artifact(built)


class TestMergeResumed:
    def _merge(self, earlier, later, planned_pairs=None):
        return artifact_merge.merge_resumed(
            earlier,
            later,
            DEFAULT_GRADING,
            planned_pairs or {(CANDIDATE_LABEL, "f")},
        )

    def test_the_two_sessions_agreeing_on_a_model_id_keep_it(self):
        earlier = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS, model_id="m-1")])
        later = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS, model_id="m-1")])

        [arm] = self._merge(earlier, later)["arms"]

        assert (arm["model_id"], arm["model_id_note"]) == ("m-1", None)

    def test_the_two_sessions_reporting_different_model_ids_say_so(self):
        earlier = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS, model_id="m-1")])
        later = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS, model_id="m-2")])

        [arm] = self._merge(earlier, later)["arms"]

        assert arm["model_id"] is None
        assert arm["model_id_note"] == "trials reported several model IDs: m-1, m-2"

    def test_a_harness_error_the_later_session_reran_stays_superseded_and_costs_still_add_up(
        self,
    ):
        earlier = _built(CANDIDATE_LABEL, [_timed_out(cost=0.5)])
        later = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS, cost=0.25)])

        merged = self._merge(earlier, later)

        [arm] = merged["arms"]
        trials = arm["fixtures"][0]["trials"]
        assert [(t["outcome"], t.get("superseded", False)) for t in trials] == [
            ("timeout", True),
            ("pass", False),
        ]
        assert arm["totals"]["actual_cost_usd"] == pytest.approx(0.75)
        [read] = artifact_read.read_artifact(merged).arms
        assert read.finished_outcomes == (Outcome.PASS,)

    def test_tier_change_eligibility_is_worked_out_again_over_the_planned_pairs(self):
        earlier = _built(CANDIDATE_LABEL, [_timed_out()])
        later = _built(CANDIDATE_LABEL, [trial_result(Outcome.PASS)])
        assert later["tier_change_eligible"]

        unplanned_pair = {(CANDIDATE_LABEL, "f"), (CANDIDATE_LABEL, "not-run")}

        assert self._merge(earlier, later)["tier_change_eligible"]
        assert not self._merge(earlier, later, unplanned_pair)["tier_change_eligible"]
