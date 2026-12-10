"""The lens-validation spend estimate: the per-trial cost of each arm and the sweep totals."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_costs import BASELINE_LABELS, costs_of
from lens_validation import estimate, planning
from lens_validation.trial_costs import MeasuredArm, TrialCosts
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
from model_effort.arm import SystemPrompt
from model_effort.trial_count import TrialCount

TRIALS = 3
OWN_CASES = len((*FINDING_CASES, CLEAN_CASE))
# Measured per-trial costs; chosen so no two products coincide.
CORRECTNESS_USD = 0.5
LENS_USD = 0.25
# test-review in the world owns one case, and its measured cost differs from the others.
OTHER_LENS_CASES = 1
OTHER_LENS_USD = 2.0


def rename_case(root: Path, stem: str, to: str) -> None:
    """Swap the case `stem` for one named `to` with the same block."""
    (root / "expected" / f"{stem}.json").unlink()
    (root / "fixtures" / f"{stem}.py").unlink()
    write_case(root, to, LENS, finding_block("race"))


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
    costs: TrialCosts,
    lens: str = LENS,
    extra_case_ids: tuple[str, ...] = (),
) -> estimate.LensEstimate:
    with planned(world, lens, extra_case_ids) as lens_plan:
        return estimate.estimate_lens(lens_plan, world.deps.pricing_table, costs)


def arms_of(lens_estimate: estimate.LensEstimate) -> dict[str, estimate.ArmEstimate]:
    return {arm.label: arm for arm in lens_estimate.arms}


class TestSweepEstimate:
    def test_baselines_run_every_case_and_the_lens_arm_only_its_own(self, lens_world):
        lens_estimate = estimate_of(
            lens_world, TrialCosts(), extra_case_ids=(OUTSIDE_CASE,)
        )

        trials = {arm.label: arm.trials for arm in lens_estimate.arms}

        assert trials == {
            "B-generalist": (OWN_CASES + 1) * TRIALS,
            "B-correctness": (OWN_CASES + 1) * TRIALS,
            LENS: OWN_CASES * TRIALS,
        }

    def test_correctness_review_runs_the_two_baselines_only(self, lens_world):
        write_case(
            lens_world.root, "off-by-one", "correctness-review", finding_block("range")
        )

        lens_estimate = estimate_of(lens_world, TrialCosts(), lens="correctness-review")

        assert [arm.label for arm in lens_estimate.arms] == [
            "B-generalist",
            "B-correctness",
        ]

    def test_each_arm_costs_what_its_own_trials_cost(self, lens_world):
        costs = {"B-generalist": 0.1, "B-correctness": 0.3, LENS: LENS_USD}

        arms = arms_of(estimate_of(lens_world, costs_of(costs)))

        assert {label: arm.per_trial_usd for label, arm in arms.items()} == costs
        assert {arm.source for arm in arms.values()} == {estimate.MEASURED}

    def test_an_arm_never_run_costs_the_dearest_arm_measured_on_its_model(
        self, lens_world
    ):
        costs = costs_of(
            {"naming-review": 0.4, "domain-review": 0.9, "B-correctness": 5}
        )

        arm = arms_of(estimate_of(lens_world, costs, lens=OTHER_LENS))[OTHER_LENS]

        # test-review, naming-review and domain-review run on sonnet, the baseline on opus.
        assert (arm.source, arm.per_trial_usd) == (estimate.SAME_MODEL, 0.9)

    def test_a_cost_measured_on_another_model_is_not_the_arms_own(self, lens_world):
        costs = TrialCosts(
            {
                OTHER_LENS: MeasuredArm("haiku", 4, 0.01),
                "naming-review": MeasuredArm("sonnet", 4, 0.4),
            }
        )

        arm = arms_of(estimate_of(lens_world, costs, lens=OTHER_LENS))[OTHER_LENS]

        assert (arm.source, arm.per_trial_usd) == (estimate.SAME_MODEL, 0.4)

    def test_an_arm_on_a_model_nothing_ran_on_costs_the_size_model_estimate(
        self, lens_world
    ):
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
                    lens_plan, lens_world.deps.pricing_table, TrialCosts()
                )
            )[LENS]

        assert (lens_arm.source, lens_arm.per_trial_usd) == (
            estimate.MODELLED,
            round(size.per_trial_usd(LENS), estimate.USD_DECIMALS),
        )
        assert lens_arm.per_trial_usd > 0

    def test_lens_and_grand_totals_match_a_hand_computed_fixture(self, lens_world):
        costs = costs_of(
            {
                **dict.fromkeys(BASELINE_LABELS, CORRECTNESS_USD),
                LENS: LENS_USD,
                OTHER_LENS: OTHER_LENS_USD,
            }
        )
        concurrency = estimate_of(lens_world, costs)
        weak_tests = estimate_of(lens_world, costs, lens=OTHER_LENS)

        sweep = estimate.SweepEstimate((concurrency, weak_tests))

        # concurrency lens: 3 own cases x 3 trials = 9 trials per arm.
        #   two baselines 2 x 9 x $0.50 = $9.00, lens arm 9 x $0.25 = $2.25 -> $11.25
        # test-review lens: 1 own case x 3 trials = 3 trials per arm.
        #   two baselines 2 x 3 x $0.50 = $3.00, lens arm 3 x $2.00 = $6.00 -> $9.00
        assert concurrency.total_usd == 11.25
        assert weak_tests.total_usd == 9.0
        assert sweep.grand_total_usd == 20.25

    def test_the_hash_is_the_same_for_the_same_inputs_and_moves_with_a_cost(
        self, lens_world
    ):
        cheap = costs_of({LENS: LENS_USD})
        dear = costs_of({LENS: LENS_USD * 2})

        def hash_with(costs):
            return estimate.SweepEstimate((estimate_of(lens_world, costs),)).hash

        assert hash_with(cheap) == hash_with(cheap)
        assert hash_with(cheap) != hash_with(dear)

    @pytest.mark.parametrize(
        "change",
        [
            lambda root: (root / "fixtures" / f"{FINDING_CASES[0]}.py").write_text("x"),
            lambda root: rename_case(root, FINDING_CASES[0], "renamed"),
        ],
        ids=["a fixture edited", "a case swapped for another"],
    )
    def test_the_hash_moves_when_the_cases_do_at_the_same_measured_cost(
        self, lens_world, change
    ):
        costs = costs_of({**dict.fromkeys(BASELINE_LABELS, 0.1), LENS: LENS_USD})
        before = estimate.SweepEstimate((estimate_of(lens_world, costs),))

        change(lens_world.root)
        after = estimate.SweepEstimate((estimate_of(lens_world, costs),))

        assert after.grand_total_usd == before.grand_total_usd
        assert after.hash != before.hash

    @pytest.mark.parametrize(
        "change",
        [
            {"model": "another-model"},
            {"effort": "another-effort"},
            {"prompt": SystemPrompt("another prompt", "a.md")},
        ],
        ids=lambda change: next(iter(change)),
    )
    def test_the_digest_covers_the_arms_configuration(self, lens_world, change):
        with planned(lens_world) as lens_plan:
            [arm] = [arm for arm in lens_plan.plan.arms if arm.label == LENS]
            fixtures = lens_plan.plan.fixtures_for(arm)

            before = estimate._inputs_sha256(arm, fixtures)
            after = estimate._inputs_sha256(
                dataclasses.replace(arm, **change), fixtures
            )

        assert after != before

    @pytest.mark.parametrize("change", [{"stem": "renamed"}, {"task": "another task"}])
    def test_the_digest_covers_a_cases_name_and_task_but_not_the_case_order(
        self, lens_world, change
    ):
        with planned(lens_world) as lens_plan:
            arm = lens_plan.plan.arms[0]
            first, *rest = lens_plan.plan.fixtures_for(arm)

            before = estimate._inputs_sha256(arm, [first, *rest])
            reordered = estimate._inputs_sha256(arm, [*rest, first])
            changed = estimate._inputs_sha256(
                arm, [dataclasses.replace(first, **change), *rest]
            )

        assert reordered == before
        assert changed != before

    def test_files_git_ignores_do_not_move_the_hash(self, tmp_path):
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "a.py").write_text("x")
        before = dict(estimate._files_of(tmp_path / "pkg"))

        (tmp_path / "pkg" / "__pycache__").mkdir()
        (tmp_path / "pkg" / "__pycache__" / "a.pyc").write_text("x")

        assert dict(estimate._files_of(tmp_path / "pkg")) == before
        assert list(before) == ["a.py"]

    def test_the_estimate_file_holds_totals_and_a_hash_of_its_content(
        self, lens_world, tmp_path
    ):
        sweep = estimate.SweepEstimate((estimate_of(lens_world, TrialCosts()),))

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

    def test_the_estimate_file_freezes_each_arms_per_trial_cost_under_the_hash(
        self, lens_world, tmp_path
    ):
        costs = costs_of({LENS: LENS_USD})
        sweep = estimate.SweepEstimate((estimate_of(lens_world, costs),))

        document = json.loads(
            estimate.write_estimate(sweep, tmp_path / "estimates").read_text(
                encoding="utf-8"
            )
        )

        frozen = {
            arm["label"]: (arm["per_trial_usd"], arm["cost_source"])
            for arm in document["lenses"][0]["arms"]
        }
        assert frozen[LENS] == (LENS_USD, estimate.MEASURED)
        assert frozen["B-generalist"][1] == estimate.MODELLED
        assert frozen["B-generalist"][0] > 0
