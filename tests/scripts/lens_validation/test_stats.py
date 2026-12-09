"""The statistics a lens decision rests on: the Wilson interval and the 2-of-3 caught rule."""

from __future__ import annotations

import json

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
import pytest
from lens_validation import lens_artifact, stats
from lens_validation.stats import CaseOutcome
from model_effort.errors import UsageError
from model_effort.outcome import TrialKind

LENS = "concurrency-review"
MATCH, MISS, ERROR = TrialKind.MATCH, TrialKind.MISS, TrialKind.HARNESS_ERROR


class TestWilsonInterval:
    def test_zero_of_80_has_an_upper_bound_below_the_cut_threshold(self):
        lower, upper = stats.wilson_interval(0, 80)

        assert lower == 0.0
        assert upper == pytest.approx(0.0458, abs=0.0005)
        assert upper < stats.CUT_THRESHOLD

    def test_zero_of_60_cannot_be_cut_which_is_why_the_floor_is_80(self):
        _lower, upper = stats.wilson_interval(0, 60)

        assert upper == pytest.approx(0.0602, abs=0.0005)
        assert upper > stats.CUT_THRESHOLD

    def test_twenty_of_80_gives_the_documented_interval(self):
        lower, upper = stats.wilson_interval(20, 80)

        assert (round(lower, 3), round(upper, 3)) == (0.168, 0.355)

    def test_all_caught_has_an_upper_bound_of_one(self):
        lower, upper = stats.wilson_interval(80, 80)

        assert upper == 1.0
        assert lower < 1.0

    @pytest.mark.parametrize(("k", "n"), [(-1, 10), (11, 10), (0, 0), (0, -5)])
    def test_counts_outside_zero_to_n_are_refused(self, k, n):
        with pytest.raises(ValueError, match=r"k=.*n="):
            stats.wilson_interval(k, n)


class TestCaseOutcome:
    @pytest.mark.parametrize(
        "trials",
        [(MATCH, MATCH, MATCH), (MATCH, MATCH, MISS), (MISS, MATCH, MATCH)],
    )
    def test_two_matching_trials_catch_the_case(self, trials):
        assert stats.case_outcome(trials) is CaseOutcome.CAUGHT

    def test_one_matching_trial_in_three_does_not_catch_the_case(self):
        assert stats.case_outcome((MATCH, MISS, MISS)) is CaseOutcome.NOT_CAUGHT

    def test_a_harness_error_is_never_a_miss(self):
        assert stats.case_outcome((MATCH, MATCH, ERROR)) is CaseOutcome.CAUGHT

    def test_a_harness_error_beside_two_misses_still_leaves_the_case_not_caught(self):
        assert stats.case_outcome((MISS, MISS, ERROR)) is CaseOutcome.NOT_CAUGHT

    @pytest.mark.parametrize(
        "trials",
        [(MATCH, ERROR, ERROR), (MISS, ERROR, ERROR), (ERROR, ERROR, ERROR), ()],
    )
    def test_fewer_than_two_gradeable_trials_leave_the_case_ungradeable(self, trials):
        assert stats.case_outcome(trials) is CaseOutcome.UNGRADEABLE

    def test_one_match_and_one_miss_with_a_harness_error_is_not_caught(self):
        assert stats.case_outcome((MATCH, MISS, ERROR)) is CaseOutcome.NOT_CAUGHT


class TestLoadLensRun:
    def test_a_run_reads_back_its_lens_cases_and_which_of_them_are_clean(self):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=2, clean=1)

        run = lens_artifact.read_lens_run(raw)

        assert run.lens == LENS
        assert run.run_id == "run-1"
        assert run.own_cases == {"f000", "f001", "c000"}
        assert run.clean_cases == {"c000"}

    def test_an_incomplete_run_is_refused_naming_its_run_id(self):
        raw = lens_artifacts.corpus_run(
            LENS, {}, findings=1, clean=0, status="incomplete", run_id="run-9"
        )

        with pytest.raises(lens_artifact.IncompleteRunError, match="run-9"):
            lens_artifact.read_lens_run(raw)

    def test_an_artifact_that_is_not_a_lens_run_is_refused(self):
        raw = lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)
        del raw[lens_artifact.META_KEY]

        with pytest.raises(KeyError, match=lens_artifact.META_KEY):
            lens_artifact.read_lens_run(raw)

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ("{not json", "JSON"),
            ("[]", "not a lens-validation artifact"),
        ],
    )
    def test_a_file_that_is_not_an_artifact_is_refused_naming_its_path(
        self, tmp_path, text, reason
    ):
        path = tmp_path / "broken.json"
        path.write_text(text, encoding="utf-8")

        with pytest.raises(UsageError, match=str(path)) as refusal:
            lens_artifact.load_lens_run(path)

        assert reason in str(refusal.value)

    def test_an_incomplete_file_is_refused_naming_its_path(self, tmp_path):
        path = tmp_path / "half.json"
        raw = lens_artifacts.corpus_run(
            LENS, {}, findings=1, clean=0, status="incomplete"
        )
        path.write_text(json.dumps(raw), encoding="utf-8")

        with pytest.raises(UsageError, match=str(path)):
            lens_artifact.load_lens_run(path)

    def test_a_file_is_read_into_a_run(self, tmp_path):
        path = tmp_path / "run.json"
        path.write_text(
            json.dumps(lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)),
            encoding="utf-8",
        )

        assert lens_artifact.load_lens_run(path).lens == LENS


GENERALIST, CORRECTNESS = "B-generalist", "B-correctness"


def metrics_of(*raws: dict) -> stats.LensMetrics:
    return stats.lens_metrics([lens_artifact.read_lens_run(raw) for raw in raws])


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
        assert metrics.finding_cases == 80
        assert metrics.unique_rate == pytest.approx(0.25)
        assert (round(metrics.interval[0], 3), round(metrics.interval[1], 3)) == (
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

    def test_a_lens_with_no_clean_case_has_no_false_positive_rate(self):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=1, clean=0)

        assert metrics_of(raw).lens_false_positive_rate is None


CORRECTNESS_REVIEW = "correctness-review"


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
        )
        [lens_arm] = [arm for arm in raw["arms"] if arm["label"] == LENS]
        lens_arm["fixtures"][0]["trials"][0]["superseded"] = True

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

        assert metrics.finding_cases == 2
        assert metrics.unique_catches == 1
        [case] = metrics.ungradeable
        assert case.case == "f001"
        assert case.trials[LENS] == stats.TrialCounts(
            matches=1, misses=0, harness_errors=2
        )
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

        assert metrics.finding_cases == 0
        assert metrics.unique_catches == 0
        assert [case.case for case in metrics.ungradeable] == ["f000"]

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

        assert metrics.clean_cases == 1
        assert metrics.lens_false_positive_rate == 1.0
        assert [case.case for case in metrics.ungradeable] == ["c000"]

    def test_b_correctness_is_not_compared_on_correctness_review_cases(self):
        raw = lens_artifacts.corpus_run(
            CORRECTNESS_REVIEW,
            {CORRECTNESS: {0}},
            findings=1,
            clean=0,
            trials={(GENERALIST, "f000"): self._two_of_three_errors()},
        )

        assert set(metrics_of(raw).ungradeable[0].trials) == {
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

        assert metrics.finding_cases == 3
        assert metrics.unique_catches == 1
        assert metrics.run_ids == ("run-a", "run-b")

    def test_runs_of_different_lenses_are_refused(self):
        with pytest.raises(ValueError, match="exactly one lens"):
            metrics_of(
                lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0),
                lens_artifacts.corpus_run("test-review", {}, findings=1, clean=0),
            )

    def test_no_runs_are_refused(self):
        with pytest.raises(ValueError, match="exactly one lens"):
            stats.lens_metrics([])
