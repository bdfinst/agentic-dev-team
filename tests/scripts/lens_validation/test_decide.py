"""The decision rule: keep, cut, run-occasionally or ambiguous, evaluated in a fixed order."""

from __future__ import annotations

import dataclasses
import json

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
import pytest
from lens_artifacts import CORRECTNESS, GENERALIST, LENS
from lens_validation import decide, field_evidence, lens_run, metrics
from lens_validation.labels import BASELINE_AGENT

CORRECTNESS_REVIEW = BASELINE_AGENT


def decision_of(raw: dict, field_share: float | None = None) -> decide.Decision:
    lens = metrics.compute_lens_metrics([lens_run.read_lens_run(raw)])
    return decide.decide(lens, field_share)


def run_of(lens: str = LENS, **kwargs) -> dict:
    return lens_artifacts.corpus_run(lens, **kwargs)


def metrics_with(**fields) -> metrics.LensMetrics:
    """Metrics of a lens that is neither clearly cut nor clearly kept, with `fields` replaced."""
    straddling = metrics.LensMetrics(
        lens=LENS,
        run_ids=("run-1",),
        gradeable_finding_case_count=80,
        clean_case_count=20,
        corpus_finding_case_count=80,
        unique_catches=4,
        unique_rate_interval=(0.02, 0.10),
        unique_severities={},
        lens_false_positive_rate=0.0,
        stronger_baseline=CORRECTNESS,
        baseline_false_positive_rate=0.10,
        mean_cost_usd=0.30,
        mean_wall_clock_s=40.0,
        harness_errors={},
        ungradeable_cases=(),
    )
    return dataclasses.replace(straddling, **fields)


class TestCut:
    def test_a_lens_with_no_unique_catch_in_80_cases_is_cut(self):
        raw = run_of(caught={})

        lens = metrics.compute_lens_metrics([lens_run.read_lens_run(raw)])

        assert lens.unique_rate_interval[1] < decide.CUT_THRESHOLD
        assert decide.decide(lens, None).kind == "cut"

    def test_a_lens_that_catches_only_what_both_baselines_catch_is_cut(self):
        shared = range(50)
        raw = run_of(caught={LENS: shared, GENERALIST: shared, CORRECTNESS: shared})

        lens = metrics.compute_lens_metrics([lens_run.read_lens_run(raw)])

        assert lens.unique_catches == 0
        assert decide.decide(lens, None).kind == "cut"

    def test_zero_unique_catches_at_the_cap_is_cut_not_run_occasionally(self):
        raw = run_of(caught={}, findings=decide.CORPUS_CAP)

        decision = decision_of(raw)

        assert (decision.kind, decision.reason) == (
            "cut",
            "unique-catch upper bound below 5%",
        )

    def test_zero_unique_catches_in_60_cases_is_not_enough_to_cut(self):
        raw = run_of(caught={}, findings=60)

        assert decision_of(raw).kind == "ambiguous"


class TestThresholdEdges:
    def test_an_upper_bound_of_exactly_the_threshold_is_not_cut(self):
        lens = metrics_with(unique_rate_interval=(0.0, decide.CUT_THRESHOLD))

        assert decide.decide(lens, None).kind == "ambiguous"

    def test_an_upper_bound_just_below_the_threshold_is_cut(self):
        lens = metrics_with(unique_rate_interval=(0.0, decide.CUT_THRESHOLD - 1e-9))

        assert decide.decide(lens, None).kind == "cut"

    def test_a_lower_bound_of_exactly_the_threshold_is_eligible_to_be_kept(self):
        lens = metrics_with(unique_rate_interval=(decide.CUT_THRESHOLD, 0.30))

        assert decide.decide(lens, None).kind == "keep"

    def test_a_lower_bound_just_below_the_threshold_is_not_kept(self):
        lens = metrics_with(unique_rate_interval=(decide.CUT_THRESHOLD - 1e-9, 0.30))

        assert decide.decide(lens, None).kind == "ambiguous"


class TestAboveTheThreshold:
    def test_a_lens_above_the_threshold_with_fewer_false_positives_is_kept(self):
        raw = run_of(
            caught={LENS: range(20)},
            flagged={CORRECTNESS: {0}, GENERALIST: {0}},
        )

        assert decision_of(raw).kind == "keep"

    def test_a_lens_with_as_many_false_positives_as_the_stronger_baseline_runs_occasionally(
        self,
    ):
        raw = run_of(caught={LENS: range(20)})

        decision = decision_of(raw)

        assert (decision.kind, decision.reason) == (
            "run-occasionally",
            "false positives",
        )

    def test_a_lens_with_more_false_positives_than_the_stronger_baseline_runs_occasionally(
        self,
    ):
        raw = run_of(caught={LENS: range(20)}, flagged={LENS: {0, 1, 2}})

        assert decision_of(raw).reason == "false positives"

    def test_a_lens_with_no_gradeable_clean_case_is_ambiguous_not_run_occasionally(
        self,
    ):
        raw = run_of(caught={LENS: range(20)}, clean=0)

        decision = decision_of(raw)

        assert (decision.kind, decision.reason) == (
            "ambiguous",
            "no gradeable clean case",
        )
        assert decision.next_corpus_size is None

    def test_a_lens_whose_clean_cases_are_all_ungradeable_has_no_gradeable_clean_case(
        self,
    ):
        raw = run_of(
            caught={LENS: range(20)},
            clean=1,
            trials={
                (LENS, "c000"): (lens_artifacts.PASS,) + (lens_artifacts.ERROR,) * 2
            },
        )

        assert decision_of(raw).reason == "no gradeable clean case"

    def test_correctness_review_with_a_unique_catch_over_the_generalist_alone_runs_occasionally(
        self,
    ):
        raw = run_of(
            CORRECTNESS_REVIEW,
            caught={CORRECTNESS: range(30), GENERALIST: range(10)},
        )

        decision = decision_of(raw)

        assert (decision.kind, decision.reason) == (
            "run-occasionally",
            "false positives",
        )

    def test_correctness_review_with_fewer_false_positives_than_the_generalist_is_kept(
        self,
    ):
        raw = run_of(
            CORRECTNESS_REVIEW,
            caught={CORRECTNESS: range(30), GENERALIST: range(10)},
            flagged={GENERALIST: {0}},
        )

        decision = decision_of(raw)

        assert decision.kind == "keep"
        assert decision.reason == (
            "unique-catch lower bound at or above 5%, with fewer false positives "
            f"than {GENERALIST}"
        )


def errors_on(*indexes: int) -> dict[str, str]:
    return {lens_artifacts.finding_case(index): "error" for index in indexes}


class TestRarity:
    def test_an_error_only_lens_rare_in_the_field_runs_occasionally(self):
        raw = run_of(caught={LENS: range(4)}, severities=errors_on(0, 1, 2, 3))

        decision = decision_of(raw, field_share=0.05)

        assert (decision.kind, decision.reason) == ("run-occasionally", "rare")

    def test_a_lens_in_a_tenth_of_the_field_is_not_rare(self):
        raw = run_of(caught={LENS: range(4)}, severities=errors_on(0, 1, 2, 3))

        assert decision_of(raw, field_share=0.10).kind == "ambiguous"

    def test_a_lens_with_a_warning_catch_is_not_rare_whatever_the_field_says(self):
        raw = run_of(
            caught={LENS: range(4)},
            severities={**errors_on(0, 1, 2), "f003": "warning"},
        )

        assert decision_of(raw, field_share=0.0).kind == "ambiguous"

    def test_a_catch_with_no_recorded_severity_is_not_known_to_be_an_error(self):
        raw = run_of(caught={LENS: range(4)})

        assert decision_of(raw, field_share=0.0).kind == "ambiguous"

    def test_a_lens_with_no_field_evidence_is_never_rare(self):
        raw = run_of(caught={LENS: range(4)}, severities=errors_on(0, 1, 2, 3))

        decision = decision_of(raw, field_share=None)

        assert decision.kind == "ambiguous"
        assert decision.next_corpus_size == 160

    def test_rarity_needs_at_least_one_unique_catch(self):
        raw = run_of(caught={}, findings=60)

        assert decision_of(raw, field_share=0.0).kind == "ambiguous"


class TestCapAndAmbiguity:
    def test_a_straddling_lens_below_the_cap_is_ambiguous_and_names_the_next_size(self):
        raw = run_of(caught={LENS: range(4)})

        decision = decision_of(raw)

        assert decision.kind == "ambiguous"
        assert decision.next_corpus_size == 160
        assert "160" in decision.reason

    def test_one_case_short_of_the_cap_extends_the_corpus_to_the_cap(self):
        raw = run_of(caught={LENS: range(10)}, findings=decide.CORPUS_CAP - 1)

        decision = decision_of(raw)

        assert decision.kind == "ambiguous"
        assert decision.next_corpus_size == decide.CORPUS_CAP

    def test_the_next_size_never_passes_the_cap(self):
        raw = run_of(caught={LENS: range(8)}, findings=160)

        assert decision_of(raw).next_corpus_size == decide.CORPUS_CAP

    def test_a_straddling_lens_at_the_cap_runs_occasionally(self):
        raw = run_of(caught={LENS: range(10)}, findings=200)

        decision = decision_of(raw)

        assert (decision.kind, decision.reason) == (
            "run-occasionally",
            "cap reached",
        )
        assert decision.next_corpus_size is None

    def test_an_ungradeable_finding_case_still_counts_towards_the_cap(self):
        raw = run_of(
            caught={LENS: range(10)},
            findings=200,
            trials={
                (LENS, "f199"): (lens_artifacts.PASS,) + (lens_artifacts.ERROR,) * 2
            },
        )

        decision = decision_of(raw)

        assert (decision.kind, decision.reason) == ("run-occasionally", "cap reached")

    def test_the_next_size_doubles_every_finding_case_the_lens_has_gradeable_or_not(
        self,
    ):
        raw = run_of(
            caught={LENS: range(5)},
            findings=100,
            trials={
                (LENS, "f099"): (lens_artifacts.PASS,) + (lens_artifacts.ERROR,) * 2
            },
        )

        assert decision_of(raw).next_corpus_size == 200

    def test_a_lens_with_no_gradeable_finding_case_is_ambiguous_with_no_next_size(self):
        raw = run_of(caught={}, findings=0)

        decision = decision_of(raw)

        assert decision.kind == "ambiguous"
        assert decision.next_corpus_size is None


class TestRuleOrder:
    def test_false_positives_decide_before_rarity(self):
        raw = run_of(caught={LENS: range(20)}, severities=errors_on(*range(20)))

        assert decision_of(raw, field_share=0.0).reason == "false positives"

    def test_rarity_decides_before_the_cap(self):
        raw = run_of(
            caught={LENS: range(10)}, findings=200, severities=errors_on(*range(10))
        )

        assert decision_of(raw, field_share=0.0).reason == "rare"


def evidence_lines(*lenses: list[str], key: str = "lenses") -> list[str]:
    return [
        json.dumps({"review_id": f"r{index}", key: names})
        for index, names in enumerate(lenses)
    ]


class TestFieldEvidence:
    def test_one_review_in_ten_listing_the_lens_gives_ten_percent_and_is_not_rare(
        self,
    ):
        lines = evidence_lines([LENS], *([["other"]] * 9))

        share = field_evidence.parse_field_evidence(lines).share(LENS)

        assert share == pytest.approx(0.10)
        raw = run_of(caught={LENS: range(4)}, severities=errors_on(0, 1, 2, 3))
        assert decision_of(raw, field_share=share).kind == "ambiguous"

    def test_a_lens_no_review_lists_has_a_share_of_zero_not_no_data(self):
        evidence = field_evidence.parse_field_evidence(
            evidence_lines(["other"], ["other"])
        )

        assert evidence.share(LENS) == 0.0

    def test_a_review_listing_a_lens_twice_counts_once(self):
        evidence = field_evidence.parse_field_evidence(
            evidence_lines([LENS, LENS], ["other"])
        )

        assert evidence.share(LENS) == pytest.approx(0.5)

    def test_a_line_naming_the_lenses_categories_is_read_the_same_way(self):
        evidence = field_evidence.parse_field_evidence(
            evidence_lines([LENS], ["other"], key="categories")
        )

        assert evidence.share(LENS) == pytest.approx(0.5)

    def test_no_reviews_give_no_data(self):
        assert field_evidence.parse_field_evidence([]).share(LENS) is None
        assert field_evidence.parse_field_evidence(["", "  "]).share(LENS) is None

    @pytest.mark.parametrize(
        "line",
        [
            "{not json",
            "[1]",
            '{"review_id": "r"}',
            '{"lenses": "concurrency-review"}',
        ],
    )
    def test_a_line_that_is_not_a_review_with_lenses_is_refused_with_its_number(
        self, line
    ):
        with pytest.raises(ValueError, match="line 2"):
            field_evidence.parse_field_evidence([*evidence_lines(["a"]), line])
