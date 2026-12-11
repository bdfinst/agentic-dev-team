"""A lens's metrics: unique catches, false positives, cost and harness errors, from known runs."""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
import pytest
from lens_artifacts import CORRECTNESS, GENERALIST, LENS
from lens_validation import lens_run
from lens_validation.labels import BASELINE_AGENT
from lens_validation.metrics import LensMetrics, TrialCounts, compute_lens_metrics
from model_effort.outcome import TrialKind

MATCH, MISS, ERROR = TrialKind.MATCH, TrialKind.MISS, TrialKind.HARNESS_ERROR
PASS_OUTCOME, ERROR_OUTCOME = lens_artifacts.PASS, lens_artifacts.ERROR


def metrics_of(*raws: dict) -> LensMetrics:
    return compute_lens_metrics([lens_run.read_lens_run(raw) for raw in raws])


class TestUniqueCatches:
    def test_the_metrics_row_comes_out_of_known_results(self):
        severities = {
            lens_artifacts.finding_case(i): "error" if i < 12 else "warning"
            for i in range(20)
        }
        raw = lens_artifacts.corpus_run(
            LENS,
            {LENS: range(20)},
            flagged={LENS: {0, 1}},
            severities=severities,
        )

        metrics = metrics_of(raw)

        assert metrics.unique_catches == 20
        assert metrics.gradeable_finding_case_count == 80
        assert metrics.unique_rate == pytest.approx(0.25)
        assert (
            round(metrics.unique_rate_interval[0], 3),
            round(metrics.unique_rate_interval[1], 3),
        ) == (
            0.168,
            0.355,
        )
        assert metrics.unique_severities == {"error": 12, "warning": 8}
        assert metrics.lens_false_positive_rate == pytest.approx(0.10)
        assert metrics.mean_cost_usd == pytest.approx(0.30)
        assert metrics.mean_wall_clock_s == pytest.approx(40.0)
        assert metrics.run_ids == ("run-1",)

    def test_a_lens_that_catches_only_what_a_baseline_catches_has_no_unique_catch(self):
        shared = range(50)
        raw = lens_artifacts.corpus_run(
            LENS, {LENS: shared, GENERALIST: shared, CORRECTNESS: shared}
        )

        assert metrics_of(raw).unique_catches == 0

    def test_a_case_either_baseline_caught_is_not_unique(self):
        raw = lens_artifacts.corpus_run(
            LENS, {LENS: {0, 1, 2}, GENERALIST: {0}, CORRECTNESS: {1}}
        )

        assert metrics_of(raw).unique_catches == 1

    def test_a_catch_whose_severity_the_run_did_not_record_is_counted_as_unknown(self):
        raw = lens_artifacts.corpus_run(
            LENS, {LENS: {0, 1}}, severities={"f000": "error"}
        )

        assert metrics_of(raw).unique_severities == {"error": 1, "unknown": 1}

    def test_the_mean_cost_and_wall_clock_are_the_lens_arms_not_a_baselines(self):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=2, clean=0)
        for arm in raw["arms"]:
            if arm["label"] == LENS:
                for fixture in arm["fixtures"]:
                    for trial in fixture["trials"]:
                        trial["cost_usd"], trial["wall_clock_s"] = 0.10, 10.0

        metrics = metrics_of(raw)

        assert metrics.mean_cost_usd == pytest.approx(0.10)
        assert metrics.mean_wall_clock_s == pytest.approx(10.0)

    def test_a_trial_that_reported_no_cost_is_left_out_of_the_mean_cost(self):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=1, clean=0)
        [lens_arm] = [arm for arm in raw["arms"] if arm["label"] == LENS]
        first = lens_arm["fixtures"][0]["trials"][0]
        first["cost_usd"], first["cost_reported"] = 0.0, False

        assert metrics_of(raw).mean_cost_usd == pytest.approx(0.30)

    def test_a_paid_harness_error_and_a_replaced_trial_count_towards_the_mean_cost_and_wall_clock(
        self,
    ):
        raw = lens_artifacts.corpus_run(
            LENS,
            {},
            findings=1,
            clean=0,
            trials={
                (LENS, "f000"): (
                    ERROR_OUTCOME,
                    PASS_OUTCOME,
                    PASS_OUTCOME,
                    PASS_OUTCOME,
                )
            },
            superseded={(LENS, "f000", 1)},
        )
        lens_artifacts.set_trial(
            raw, LENS, "f000", 1, cost_usd=0.90, wall_clock_s=100.0
        )

        result = metrics_of(raw)

        # The replaced harness error was dispatched and paid for: (0.90 + 3 * 0.30) / 4.
        assert result.mean_cost_usd == pytest.approx(0.45)
        assert result.mean_wall_clock_s == pytest.approx((100.0 + 3 * 40.0) / 4)

    def test_a_trial_with_no_reported_cost_still_counts_towards_the_mean_wall_clock(
        self,
    ):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=1, clean=0)
        lens_artifacts.set_trial(
            raw, LENS, "f000", 1, cost_usd=0.0, cost_reported=False, wall_clock_s=100.0
        )

        result = metrics_of(raw)

        assert result.mean_cost_usd == pytest.approx(0.30)
        assert result.mean_wall_clock_s == pytest.approx((100.0 + 2 * 40.0) / 3)

    def test_a_lens_with_no_clean_case_has_no_false_positive_rate(self):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=1, clean=0)

        assert metrics_of(raw).lens_false_positive_rate is None


CORRECTNESS_REVIEW = BASELINE_AGENT


class TestCorrectnessReviewIsJudgedAgainstTheGeneralistOnly:
    def test_a_case_b_correctness_also_caught_still_counts_when_the_generalist_missed_it(
        self,
    ):
        raw = lens_artifacts.corpus_run(
            CORRECTNESS_REVIEW, {CORRECTNESS: range(30), GENERALIST: range(10)}
        )

        metrics = metrics_of(raw)

        assert metrics.unique_catches == 20
        assert metrics.stronger_baseline == GENERALIST

    def test_the_lens_arm_reads_the_trials_the_baseline_ran_once(self):
        raw = lens_artifacts.corpus_run(
            CORRECTNESS_REVIEW,
            {CORRECTNESS: {0}},
            findings=1,
            clean=1,
            flagged={CORRECTNESS: {0}},
        )

        metrics = metrics_of(raw)

        assert metrics.unique_catches == 1
        assert metrics.lens_false_positive_rate == 1.0

    def test_a_catch_only_the_generalist_made_is_not_the_lenses(self):
        raw = lens_artifacts.corpus_run(
            CORRECTNESS_REVIEW, {CORRECTNESS: {0}, GENERALIST: {0, 1}}
        )

        assert metrics_of(raw).unique_catches == 0


class TestHarnessErrors:
    def test_two_matching_trials_and_a_harness_error_catch_the_case_and_count_the_error(
        self,
    ):
        raw = lens_artifacts.corpus_run(
            LENS,
            {},
            findings=1,
            clean=0,
            trials={
                (LENS, "f000"): (
                    lens_artifacts.PASS,
                    lens_artifacts.PASS,
                    lens_artifacts.ERROR,
                )
            },
        )

        metrics = metrics_of(raw)

        assert metrics.unique_catches == 1
        assert metrics.harness_errors[LENS] == 1
        assert metrics.harness_errors[GENERALIST] == 0

    def test_a_harness_error_of_correctness_review_is_counted_once_not_under_both_labels(
        self,
    ):
        raw = lens_artifacts.corpus_run(
            CORRECTNESS_REVIEW,
            {},
            findings=1,
            clean=0,
            trials={
                (CORRECTNESS, "f000"): (
                    lens_artifacts.PASS,
                    lens_artifacts.PASS,
                    lens_artifacts.ERROR,
                )
            },
        )

        assert metrics_of(raw).harness_errors == {CORRECTNESS: 1, GENERALIST: 0}

    def test_a_harness_error_a_later_run_replaced_is_not_counted(self):
        raw = lens_artifacts.corpus_run(
            LENS,
            {},
            findings=1,
            clean=0,
            trials={
                (LENS, "f000"): (
                    lens_artifacts.ERROR,
                    lens_artifacts.PASS,
                    lens_artifacts.PASS,
                    lens_artifacts.PASS,
                )
            },
            superseded={(LENS, "f000", 1)},
        )

        metrics = metrics_of(raw)

        assert metrics.harness_errors[LENS] == 0
        assert metrics.unique_catches == 1


class TestUngradeableCases:
    def _two_of_three_errors(self):
        return (lens_artifacts.PASS, lens_artifacts.ERROR, lens_artifacts.ERROR)

    def test_a_case_the_lens_cannot_grade_is_listed_and_counts_for_nothing(self):
        raw = lens_artifacts.corpus_run(
            LENS,
            {LENS: {0, 1}},
            findings=3,
            clean=0,
            trials={(LENS, "f001"): self._two_of_three_errors()},
        )

        metrics = metrics_of(raw)

        assert metrics.gradeable_finding_case_count == 2
        assert metrics.unique_catches == 1
        [case] = metrics.ungradeable_cases
        assert case.case_id == "f001"
        assert case.trials[LENS] == TrialCounts(matches=1, misses=0, harness_errors=2)
        assert set(case.trials) == {LENS, GENERALIST, CORRECTNESS}

    def test_a_case_a_baseline_cannot_grade_is_not_decided_either(self):
        raw = lens_artifacts.corpus_run(
            LENS,
            {LENS: {0}},
            findings=1,
            clean=0,
            trials={(GENERALIST, "f000"): self._two_of_three_errors()},
        )

        metrics = metrics_of(raw)

        assert metrics.gradeable_finding_case_count == 0
        assert metrics.unique_catches == 0
        assert [case.case_id for case in metrics.ungradeable_cases] == ["f000"]

    def test_a_clean_case_nobody_can_grade_leaves_the_false_positive_rate_alone(self):
        raw = lens_artifacts.corpus_run(
            LENS,
            {},
            findings=1,
            clean=2,
            flagged={LENS: {1}},
            trials={(LENS, "c000"): self._two_of_three_errors()},
        )

        metrics = metrics_of(raw)

        assert metrics.clean_case_count == 1
        assert metrics.lens_false_positive_rate == 1.0
        assert [case.case_id for case in metrics.ungradeable_cases] == ["c000"]

    def test_b_correctness_is_not_compared_on_correctness_review_cases(self):
        raw = lens_artifacts.corpus_run(
            CORRECTNESS_REVIEW,
            {CORRECTNESS: {0}},
            findings=1,
            clean=0,
            trials={(GENERALIST, "f000"): self._two_of_three_errors()},
        )

        assert set(metrics_of(raw).ungradeable_cases[0].trials) == {
            CORRECTNESS_REVIEW,
            GENERALIST,
        }


class TestStrongerBaseline:
    def test_the_baseline_with_more_catches_is_the_stronger(self):
        raw = lens_artifacts.corpus_run(LENS, {GENERALIST: {0, 1}, CORRECTNESS: {0}})

        assert metrics_of(raw).stronger_baseline == GENERALIST

    def test_on_equal_catches_the_baseline_with_fewer_false_positives_is_stronger(self):
        raw = lens_artifacts.corpus_run(
            LENS,
            {GENERALIST: {0}, CORRECTNESS: {1}},
            flagged={CORRECTNESS: {0, 1}, GENERALIST: {0}},
        )

        metrics = metrics_of(raw)

        assert metrics.stronger_baseline == GENERALIST
        assert metrics.baseline_false_positive_rate == pytest.approx(1 / 20)

    def test_a_full_tie_goes_to_b_correctness(self):
        raw = lens_artifacts.corpus_run(
            LENS,
            {GENERALIST: {0}, CORRECTNESS: {1}},
            flagged={CORRECTNESS: {0}, GENERALIST: {0}},
        )

        assert metrics_of(raw).stronger_baseline == CORRECTNESS


class TestPooledRuns:
    def test_the_last_run_covering_a_case_replaces_the_earlier_ones(self):
        earlier = lens_artifacts.corpus_run(
            LENS, {LENS: {0, 1}}, findings=2, clean=0, run_id="run-a"
        )
        later = lens_artifacts.corpus_run(
            LENS, {LENS: {2}}, findings=3, clean=0, run_id="run-b"
        )
        # `later` has f000, f001 and f002; the lens misses f000 and f001 there.

        metrics = metrics_of(earlier, later)

        assert metrics.gradeable_finding_case_count == 3
        assert metrics.unique_catches == 1
        assert metrics.run_ids == ("run-a", "run-b")

    def test_a_later_run_that_omits_an_arm_on_a_case_replaces_the_whole_case(self):
        everyone = {
            "f000": lens_artifacts.CAUGHT,
        }
        earlier = lens_artifacts.run_artifact(
            LENS,
            {LENS: everyone, GENERALIST: everyone, CORRECTNESS: everyone},
            run_id="run-a",
        )
        later = lens_artifacts.run_artifact(
            LENS, {LENS: everyone, CORRECTNESS: everyone}, run_id="run-b"
        )

        result = metrics_of(earlier, later)

        assert result.gradeable_finding_case_count == 0, (
            "the generalist has no trial left on f000"
        )
        [case] = result.ungradeable_cases
        assert case.case_id == "f000"
        assert case.trials[GENERALIST] == TrialCounts(0, 0, 0)

    def test_runs_of_different_lenses_are_refused(self):
        with pytest.raises(ValueError, match="exactly one lens"):
            metrics_of(
                lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0),
                lens_artifacts.corpus_run("test-review", {}, findings=1, clean=0),
            )

    def test_no_runs_are_refused(self):
        with pytest.raises(ValueError, match="exactly one lens"):
            compute_lens_metrics([])
