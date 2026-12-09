"""The lens-validation spend estimate: the metering reader, the per-dispatch cost and the sweep totals."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_metering import meter_row, write_dispatch_costs, write_metering
from lens_validation import estimate, metering, planning
from lens_world import (
    CLEAN_CASE,
    FINDING_CASES,
    LENS,
    OTHER_LENS,
    OUTSIDE_CASE,
    LensWorld,
    finding_block,
    write_case,
)
from model_effort import estimate as size_model
from model_effort.trial_count import TrialCount

CORRECTNESS_TYPE = "dev-team:correctness-review"


class TestMeteringReader:
    def test_a_record_with_a_dispatch_count_costs_its_total_over_the_count(
        self, tmp_path
    ):
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row(
                    "s1", {CORRECTNESS_TYPE: 6.0}, dispatches={CORRECTNESS_TYPE: 3}
                )
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        assert (meter.per_dispatch_usd, meter.dispatches, meter.sessions) == (2.0, 3, 1)

    def test_a_whole_session_cost_with_no_dispatch_count_is_not_a_per_dispatch_cost(
        self, tmp_path
    ):
        path = write_metering(
            tmp_path / "m.jsonl", [meter_row("s1", {CORRECTNESS_TYPE: 6.0})]
        )

        assert metering.read_metering(path).for_agent("correctness-review") is None

    @pytest.mark.parametrize("count", [0, -2, 1.5, True, "3", None])
    def test_a_dispatch_count_that_is_not_a_positive_integer_gives_no_meter(
        self, tmp_path, count
    ):
        row = meter_row("s1", {CORRECTNESS_TYPE: 6.0})
        row["by_agent_type"][CORRECTNESS_TYPE]["dispatches"] = count
        path = write_metering(tmp_path / "m.jsonl", [row])

        assert metering.read_metering(path).for_agent("correctness-review") is None

    def test_sessions_are_pooled_by_dispatch_not_averaged_by_session(self, tmp_path):
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row(
                    "s1", {CORRECTNESS_TYPE: 1.0}, dispatches={CORRECTNESS_TYPE: 1}
                ),
                meter_row(
                    "s2",
                    {CORRECTNESS_TYPE: 5.0, "dev-team:other": 9.0},
                    dispatches={CORRECTNESS_TYPE: 3, "dev-team:other": 3},
                ),
                meter_row("s3", {"dev-team:other": 5.0}),
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        # (1.0 + 5.0) over (1 + 3) dispatches; averaging the sessions would say 1.33.
        assert (meter.per_dispatch_usd, meter.dispatches, meter.sessions) == (1.5, 4, 2)

    def test_a_session_counts_by_its_final_row_not_every_snapshot(self, tmp_path):
        counted = {CORRECTNESS_TYPE: 2}
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row("s1", {CORRECTNESS_TYPE: 1.0}, dispatches=counted),
                meter_row("s1", {CORRECTNESS_TYPE: 2.0}, dispatches=counted),
                meter_row("s2", {CORRECTNESS_TYPE: 4.0}, dispatches=counted),
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        # (2.0 + 4.0) over (2 + 2) dispatches.
        assert (meter.per_dispatch_usd, meter.sessions) == (1.5, 2)

    def test_a_row_without_a_transcript_is_skipped(self, tmp_path):
        anonymous = meter_row(
            "x", {CORRECTNESS_TYPE: 100.0}, dispatches={CORRECTNESS_TYPE: 1}
        )
        del anonymous["transcript"]
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                anonymous,
                meter_row(
                    "s1", {CORRECTNESS_TYPE: 2.0}, dispatches={CORRECTNESS_TYPE: 2}
                ),
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        assert (meter.per_dispatch_usd, meter.sessions) == (1.0, 1)

    def test_wall_clock_is_per_dispatch_over_the_sessions_that_measured_it(
        self, tmp_path
    ):
        two = {CORRECTNESS_TYPE: 2}
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row("s1", {CORRECTNESS_TYPE: 1.0}, dispatches=two),
                meter_row("s2", {CORRECTNESS_TYPE: 1.0}, {CORRECTNESS_TYPE: 30.0}, two),
                meter_row("s3", {CORRECTNESS_TYPE: 1.0}, {CORRECTNESS_TYPE: 50.0}, two),
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        # (30 + 50) s over the 4 dispatches of the two timed sessions.
        assert meter.per_dispatch_wall_s == 20.0

    def test_wall_clock_is_none_when_no_session_measured_it(self, tmp_path):
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row(
                    "s1", {CORRECTNESS_TYPE: 1.0}, dispatches={CORRECTNESS_TYPE: 1}
                )
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        assert meter.per_dispatch_wall_s is None

    @pytest.mark.parametrize(
        "timing",
        [
            "slow",
            [1, 2],
            {CORRECTNESS_TYPE: "fast"},
            {CORRECTNESS_TYPE: {"wall_s": True}},
        ],
        ids=["not-an-object", "a-list", "entry-not-an-object", "wall-is-a-boolean"],
    )
    def test_a_bad_timing_block_costs_the_wall_clock_but_not_the_cost(
        self, tmp_path, timing
    ):
        row = meter_row("s1", {CORRECTNESS_TYPE: 2.0}, dispatches={CORRECTNESS_TYPE: 2})
        row["timing_by_agent_type"] = timing
        path = write_metering(tmp_path / "m.jsonl", [row])

        meter = metering.read_metering(path).for_agent("correctness-review")

        assert (meter.per_dispatch_usd, meter.per_dispatch_wall_s) == (1.0, None)

    def test_an_agent_no_session_ran_has_no_meter(self, tmp_path):
        path = write_metering(tmp_path / "m.jsonl", [meter_row("s1", {"main": 1.0})])

        assert metering.read_metering(path).for_agent("correctness-review") is None

    def test_a_missing_file_gives_no_meters(self, tmp_path):
        assert metering.read_metering(tmp_path / "absent.jsonl").by_agent_type == {}

    def test_torn_and_foreign_lines_are_skipped_and_the_rest_read(self, tmp_path):
        counted = {CORRECTNESS_TYPE: 1, "dev-team:bad": 1, "dev-team:flag": 1}
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                '{"transcript": "torn", "by_agent',
                "[1, 2]",
                json.dumps({"transcript": "no-agents"}),
                meter_row(
                    "s1",
                    {
                        CORRECTNESS_TYPE: 2.0,
                        "dev-team:bad": "free",
                        "dev-team:flag": True,
                    },
                    dispatches=counted,
                ),
            ],
        )

        read = metering.read_metering(path)

        assert read.for_agent("correctness-review").per_dispatch_usd == 2.0
        assert read.for_agent("bad") is None
        assert read.for_agent("flag") is None


TRIALS = 3
OWN_CASES = len((*FINDING_CASES, CLEAN_CASE))
# Per-dispatch costs a metering fixture records; chosen so no two products coincide.
CORRECTNESS_USD = 0.5
LENS_USD = 0.25
# test-review in the world owns one case, and its metered cost differs from the others.
OTHER_LENS_CASES = 1
OTHER_LENS_USD = 2.0


@contextmanager
def planned(world: LensWorld, lens: str = LENS, extra_case_ids: tuple[str, ...] = ()):
    deps = world.deps
    with planning.plan_lens_run(
        lens,
        trials=TrialCount(TRIALS, "test"),
        extra_case_ids=extra_case_ids,
        runs_dir=world.runs_dir,
        now=deps.clock(),
        rng=deps.rng,
        git_sha=None,
        eval_paths=deps.eval_paths,
        pricing_table=deps.pricing_table,
    ) as lens_plan:
        yield lens_plan


def estimate_of(
    world: LensWorld,
    meters: metering.Metering,
    lens: str = LENS,
    extra_case_ids: tuple[str, ...] = (),
) -> estimate.LensEstimate:
    with planned(world, lens, extra_case_ids) as lens_plan:
        return estimate.estimate_lens(lens_plan, world.deps.pricing_table, meters)


def arms_of(lens_estimate: estimate.LensEstimate) -> dict[str, estimate.ArmEstimate]:
    return {arm.label: arm for arm in lens_estimate.arms}


def metered(path: Path, per_dispatch_usd: dict[str, float]) -> metering.Metering:
    """Metering in which each agent's dispatches cost what `per_dispatch_usd` says."""
    return metering.read_metering(write_dispatch_costs(path, per_dispatch_usd))


class TestSweepEstimate:
    def test_baselines_dispatch_every_case_and_the_lens_arm_only_its_own(
        self, lens_world
    ):
        lens_estimate = estimate_of(
            lens_world, metering.Metering({}), extra_case_ids=(OUTSIDE_CASE,)
        )

        dispatches = {arm.label: arm.dispatches for arm in lens_estimate.arms}

        assert dispatches == {
            "B-generalist": (OWN_CASES + 1) * TRIALS,
            "B-correctness": (OWN_CASES + 1) * TRIALS,
            LENS: OWN_CASES * TRIALS,
        }

    def test_correctness_review_runs_the_two_baselines_only(self, lens_world):
        write_case(
            lens_world.root, "off-by-one", "correctness-review", finding_block("range")
        )

        lens_estimate = estimate_of(
            lens_world, metering.Metering({}), lens="correctness-review"
        )

        assert [arm.label for arm in lens_estimate.arms] == [
            "B-generalist",
            "B-correctness",
        ]

    def test_an_agent_whose_metering_counts_its_dispatches_costs_its_per_dispatch_mean(
        self, lens_world, tmp_path
    ):
        meters = metered(tmp_path / "m.jsonl", {LENS: LENS_USD})

        lens_arm = arms_of(estimate_of(lens_world, meters))[LENS]

        assert (lens_arm.source, lens_arm.per_dispatch_usd) == (
            estimate.METERED,
            LENS_USD,
        )

    def test_both_baselines_are_metered_as_correctness_review(
        self, lens_world, tmp_path
    ):
        meters = metered(tmp_path / "m.jsonl", {"correctness-review": CORRECTNESS_USD})

        arms = arms_of(estimate_of(lens_world, meters))

        for label in ("B-generalist", "B-correctness"):
            assert (arms[label].source, arms[label].per_dispatch_usd) == (
                estimate.METERED,
                CORRECTNESS_USD,
            )

    def test_an_agent_without_metering_costs_the_size_model_estimate(self, lens_world):
        with planned(lens_world) as lens_plan:
            plan = lens_plan.plan
            size = size_model.estimate_run(
                plan.arms,
                plan.fixtures,
                TRIALS,
                lens_world.deps.pricing_table,
                arm_fixtures={arm.label: plan.fixtures_for(arm) for arm in plan.arms},
            )
            lens_arm = arms_of(
                estimate.estimate_lens(
                    lens_plan, lens_world.deps.pricing_table, metering.Metering({})
                )
            )[LENS]

        assert (lens_arm.source, lens_arm.per_dispatch_usd) == (
            estimate.MODELLED,
            round(size.per_trial_usd(LENS), estimate.USD_DECIMALS),
        )
        assert lens_arm.per_dispatch_usd > 0

    def test_a_whole_session_cost_without_a_dispatch_count_is_not_used(
        self, lens_world, tmp_path
    ):
        path = write_metering(
            tmp_path / "m.jsonl", [meter_row("s1", {f"dev-team:{LENS}": 500.0})]
        )

        lens_arm = arms_of(estimate_of(lens_world, metering.read_metering(path)))[LENS]

        assert lens_arm.source == estimate.MODELLED
        assert lens_arm.per_dispatch_usd < 500.0

    def test_a_metered_cost_of_zero_falls_back_to_the_size_model(
        self, lens_world, tmp_path
    ):
        meters = metered(tmp_path / "m.jsonl", {LENS: 0.0})

        assert (
            arms_of(estimate_of(lens_world, meters))[LENS].source == estimate.MODELLED
        )

    def test_lens_and_grand_totals_match_a_hand_computed_fixture(
        self, lens_world, tmp_path
    ):
        meters = metered(
            tmp_path / "m.jsonl",
            {
                "correctness-review": CORRECTNESS_USD,
                LENS: LENS_USD,
                OTHER_LENS: OTHER_LENS_USD,
            },
        )
        concurrency = estimate_of(lens_world, meters)
        weak_tests = estimate_of(lens_world, meters, lens=OTHER_LENS)

        sweep = estimate.SweepEstimate((concurrency, weak_tests))

        # concurrency lens: 3 own cases x 3 trials = 9 dispatches per arm.
        #   two baselines 2 x 9 x $0.50 = $9.00, lens arm 9 x $0.25 = $2.25 -> $11.25
        # test-review lens: 1 own case x 3 trials = 3 dispatches per arm.
        #   two baselines 2 x 3 x $0.50 = $3.00, lens arm 3 x $2.00 = $6.00 -> $9.00
        assert concurrency.total_usd == 11.25
        assert weak_tests.total_usd == 9.0
        assert sweep.grand_total_usd == 20.25

    def test_the_hash_is_the_same_for_the_same_inputs_and_moves_with_a_cost(
        self, lens_world, tmp_path
    ):
        cheap = metered(tmp_path / "a.jsonl", {LENS: LENS_USD})
        dear = metered(tmp_path / "b.jsonl", {LENS: LENS_USD * 2})

        def hash_with(meters):
            return estimate.SweepEstimate((estimate_of(lens_world, meters),)).hash

        assert hash_with(cheap) == hash_with(cheap)
        assert hash_with(cheap) != hash_with(dear)

    def test_the_estimate_file_holds_totals_and_a_hash_of_its_content(
        self, lens_world, tmp_path
    ):
        sweep = estimate.SweepEstimate(
            (estimate_of(lens_world, metering.Metering({})),)
        )

        written = estimate.write_estimate(sweep, tmp_path / "estimates")
        document = json.loads(written.read_text(encoding="utf-8"))

        content = {key: value for key, value in document.items() if key != "hash"}
        canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
        assert written.name == f"{document['hash']}.json"
        assert document["hash"] == hashlib.sha256(canonical.encode()).hexdigest()
        assert document["grand_total_usd"] == sweep.grand_total_usd
        assert [lens["total_usd"] for lens in document["lenses"]] == [
            sweep.lenses[0].total_usd
        ]

    def test_the_estimate_file_freezes_each_arms_per_dispatch_cost_under_the_hash(
        self, lens_world, tmp_path
    ):
        meters = metered(tmp_path / "m.jsonl", {LENS: LENS_USD})
        sweep = estimate.SweepEstimate((estimate_of(lens_world, meters),))

        document = json.loads(
            estimate.write_estimate(sweep, tmp_path / "estimates").read_text(
                encoding="utf-8"
            )
        )

        frozen = {
            arm["label"]: (arm["per_dispatch_usd"], arm["cost_source"])
            for arm in document["lenses"][0]["arms"]
        }
        assert frozen[LENS] == (LENS_USD, estimate.METERED)
        assert frozen["B-generalist"][1] == estimate.MODELLED
        assert frozen["B-generalist"][0] > 0
