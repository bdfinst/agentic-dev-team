"""The lens-validation spend estimate: the metering reader, the per-dispatch cost and the sweep totals."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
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


def meter_row(
    transcript: str, costs: dict[str, float], walls: dict[str, float] | None = None
) -> dict:
    row = {
        "transcript": transcript,
        "by_agent_type": {agent: {"cost_usd": usd} for agent, usd in costs.items()},
    }
    if walls is not None:
        row["timing_by_agent_type"] = {
            agent: {"wall_s": seconds, "tool_s": 0.0}
            for agent, seconds in walls.items()
        }
    return row


def write_metering(path: Path, rows: list[dict | str]) -> Path:
    lines = [row if isinstance(row, str) else json.dumps(row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class TestMeteringReader:
    def test_agent_cost_is_the_mean_over_sessions_that_ran_it(self, tmp_path):
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row("s1", {CORRECTNESS_TYPE: 1.0}),
                meter_row("s2", {CORRECTNESS_TYPE: 3.0, "dev-team:other": 9.0}),
                meter_row("s3", {"dev-team:other": 5.0}),
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        assert (meter.cost_usd, meter.sessions) == (2.0, 2)

    def test_a_session_counts_by_its_final_row_not_every_snapshot(self, tmp_path):
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row("s1", {CORRECTNESS_TYPE: 1.0}),
                meter_row("s1", {CORRECTNESS_TYPE: 2.0}),
                meter_row("s2", {CORRECTNESS_TYPE: 4.0}),
            ],
        )

        meter = metering.read_metering(path).for_agent("correctness-review")

        assert (meter.cost_usd, meter.sessions) == (3.0, 2)

    def test_wall_clock_is_the_mean_of_the_sessions_that_measured_it(self, tmp_path):
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                meter_row("s1", {CORRECTNESS_TYPE: 1.0}),
                meter_row("s2", {CORRECTNESS_TYPE: 1.0}, {CORRECTNESS_TYPE: 30.0}),
                meter_row("s3", {CORRECTNESS_TYPE: 1.0}, {CORRECTNESS_TYPE: 50.0}),
            ],
        )

        assert (
            metering.read_metering(path).for_agent("correctness-review").wall_s == 40.0
        )

    def test_wall_clock_is_none_when_no_session_measured_it(self, tmp_path):
        path = write_metering(
            tmp_path / "m.jsonl", [meter_row("s1", {CORRECTNESS_TYPE: 1.0})]
        )

        assert (
            metering.read_metering(path).for_agent("correctness-review").wall_s is None
        )

    def test_an_agent_no_session_ran_has_no_meter(self, tmp_path):
        path = write_metering(tmp_path / "m.jsonl", [meter_row("s1", {"main": 1.0})])

        assert metering.read_metering(path).for_agent("correctness-review") is None

    def test_a_missing_file_gives_no_meters(self, tmp_path):
        assert metering.read_metering(tmp_path / "absent.jsonl").by_agent_type == {}

    def test_torn_and_foreign_lines_are_skipped_and_the_rest_read(self, tmp_path):
        path = write_metering(
            tmp_path / "m.jsonl",
            [
                '{"transcript": "torn", "by_agent',
                "[1, 2]",
                json.dumps({"transcript": "no-agents"}),
                meter_row("s1", {CORRECTNESS_TYPE: 2.0, "dev-team:bad": "free"}),
            ],
        )

        read = metering.read_metering(path)

        assert read.for_agent("correctness-review").cost_usd == 2.0
        assert read.for_agent("bad") is None


TRIALS = 3
OWN_CASES = len((*FINDING_CASES, CLEAN_CASE))
# Per-dispatch costs a metering fixture records; chosen so no two products coincide.
CORRECTNESS_USD = 0.5
LENS_USD = 0.25
# test-review in the world owns one case, and its metered cost differs from the others.
OTHER_LENS_CASES = 1
OTHER_LENS_USD = 1.0


@contextmanager
def planned(world: LensWorld, lens: str = LENS, extra_cases: tuple[str, ...] = ()):
    deps = world.deps
    with planning.plan_lens_run(
        lens,
        trials=TrialCount(TRIALS, "test"),
        extra_cases=extra_cases,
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
    extra_cases: tuple[str, ...] = (),
) -> estimate.LensEstimate:
    with planned(world, lens, extra_cases) as lens_plan:
        return estimate.estimate_lens(lens_plan, world.deps.pricing_table, meters)


def arms_of(lens_estimate: estimate.LensEstimate) -> dict[str, estimate.ArmEstimate]:
    return {arm.label: arm for arm in lens_estimate.arms}


def metered(path: Path, costs: dict[str, float]) -> metering.Metering:
    rows = [meter_row("s1", {f"dev-team:{agent}": usd for agent, usd in costs.items()})]
    return metering.read_metering(write_metering(path, rows))


class TestSweepEstimate:
    def test_baselines_dispatch_every_case_and_the_lens_arm_only_its_own(
        self, lens_world
    ):
        lens_estimate = estimate_of(
            lens_world, metering.Metering({}), extra_cases=(OUTSIDE_CASE,)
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

    def test_an_agent_with_metering_costs_its_recorded_mean_per_dispatch(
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

    def test_a_metered_mean_of_zero_falls_back_to_the_size_model(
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

        # Two baselines over 3 own cases, then the lens arm over them, 3 trials each.
        assert concurrency.total_usd == (
            2 * OWN_CASES * TRIALS * CORRECTNESS_USD + OWN_CASES * TRIALS * LENS_USD
        )
        assert weak_tests.total_usd == (
            2 * OTHER_LENS_CASES * TRIALS * CORRECTNESS_USD
            + OTHER_LENS_CASES * TRIALS * OTHER_LENS_USD
        )
        assert sweep.grand_total_usd == concurrency.total_usd + weak_tests.total_usd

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
