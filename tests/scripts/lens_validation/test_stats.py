"""The statistics a lens decision rests on: the Wilson interval and the 2-of-3 caught rule."""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_validation import decide, stats
from lens_validation.stats import CaseOutcome
from model_effort.outcome import TrialKind

MATCH, MISS, ERROR = TrialKind.MATCH, TrialKind.MISS, TrialKind.HARNESS_ERROR


class TestWilsonInterval:
    def test_zero_of_80_has_an_upper_bound_below_the_cut_threshold(self):
        lower, upper = stats.wilson_interval(0, 80)

        assert lower == 0.0
        assert upper == pytest.approx(0.0458, abs=0.0005)
        assert upper < decide.CUT_THRESHOLD

    def test_zero_of_60_cannot_be_cut_which_is_why_the_floor_is_80(self):
        _lower, upper = stats.wilson_interval(0, 60)

        assert upper == pytest.approx(0.0602, abs=0.0005)
        assert upper > decide.CUT_THRESHOLD

    def test_twenty_of_80_gives_the_documented_interval(self):
        lower, upper = stats.wilson_interval(20, 80)

        assert (round(lower, 3), round(upper, 3)) == (0.168, 0.355)

    def test_all_caught_has_an_upper_bound_of_one(self):
        lower, upper = stats.wilson_interval(80, 80)

        assert upper == 1.0
        assert lower == pytest.approx(0.954, abs=0.001)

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
