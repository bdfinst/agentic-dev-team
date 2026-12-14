"""Cost estimation (model_effort.estimate)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from ab_constants import (
    BASELINE_TWO_ARM_ESTIMATE,
    CANDIDATE_TWO_ARM_ESTIMATE,
    PINNED_CHARS_PER_TOKEN,
    PINNED_OUTPUT_TOKENS,
    PINNED_TURN_MULTIPLIER,
    SCOUT_HAIKU_ARGS,
    SCOUT_TRIALS,
    TEST_PRICING,
)
from ab_inputs import make_directory_fixture, make_file_fixture
from ab_results import flat_run_estimate, trial_result
from ab_world import arm_block, cli, passing_stub, read_artifact
from model_effort import estimate, invocation
from model_effort import fixtures as fixture_resolution
from model_effort.arm import BASELINE_LABEL, CANDIDATE_LABEL, Arm, SystemPrompt
from model_effort.errors import UsageError
from model_effort.fixtures import staged_name
from model_effort.outcome import Outcome


def _file_fixture_of_size(
    root: Path, name: str, size: int
) -> fixture_resolution.ResolvedFixture:
    path = root / name
    path.write_bytes(b"x" * size)
    return fixture_resolution.ResolvedFixture(
        stem=path.stem,
        path=path,
        kind=fixture_resolution.FixtureKind.FILE,
        expected_clean=False,
    )


def _priced_arm(label: str, model: str) -> Arm:
    return Arm(label=label, model=model, effort="high")


class TestFixtureSize:
    def test_file_size_is_its_byte_count(self, tmp_path):
        fixture = make_file_fixture(tmp_path, "form.html", "<form></form>")

        assert estimate.fixture_size_bytes(fixture) == 13

    def test_directory_size_sums_every_file_in_nested_directories(self, tmp_path):
        fixture = make_directory_fixture(tmp_path)

        assert estimate.fixture_size_bytes(fixture) == 6 + 12 + 13


class TestEstimateRun:
    @pytest.fixture(autouse=True)
    def pinned_constants(self, monkeypatch):
        monkeypatch.setattr(estimate, "CHARS_PER_TOKEN", PINNED_CHARS_PER_TOKEN)
        monkeypatch.setattr(estimate, "TOOL_TURN_MULTIPLIER", PINNED_TURN_MULTIPLIER)
        monkeypatch.setattr(estimate, "OUTPUT_TOKENS_PER_TRIAL", PINNED_OUTPUT_TOKENS)

    def _estimate(
        self,
        tmp_path,
        fixtures,
        arms=None,
        trials=3,
        pricing_table=TEST_PRICING,
        completed=(),
    ):
        # Each trial sends 4000 chars (system prompt padded to fill what the 3000-char
        # fixture and the user prompt leave) = 1000 tokens, doubled by the pinned
        # turn multiplier.
        arms = arms or [
            _priced_arm("baseline", "sonnet"),
            _priced_arm("candidate", "haiku"),
        ]
        prompt_chars = len(invocation.build_user_prompt(staged_name(fixtures[0].path)))
        prompt = SystemPrompt("s" * (4000 - 3000 - prompt_chars), "agent.md")
        return estimate.estimate_run(
            [dataclasses.replace(arm, prompt=prompt) for arm in arms],
            fixtures,
            trials,
            pricing_table,
            completed=completed,
        )

    def test_each_arm_costs_input_plus_output_priced_times_fixtures_times_trials(
        self, tmp_path
    ):
        fixtures = [
            _file_fixture_of_size(tmp_path, "a.txt", 3000),
            _file_fixture_of_size(tmp_path, "b.txt", 3000),
        ]

        result = self._estimate(tmp_path, fixtures)

        # Per trial across both fixtures: 4000 input tokens, 200 output tokens.
        # pricey: (4000*4 + 200*20) / 1e6 = 0.02, x3 trials. cheap: (4000*1 + 200*5) / 1e6 = 0.005, x3.
        assert result.cost_usd_for_arm("baseline") == pytest.approx(0.06)
        assert result.cost_usd_for_arm("candidate") == pytest.approx(0.015)
        assert result.estimated_total_usd == pytest.approx(0.075)

    def test_trials_already_completed_are_not_priced_and_the_per_trial_estimate_holds(
        self, tmp_path
    ):
        fixtures = [
            _file_fixture_of_size(tmp_path, "a.txt", 3000),
            _file_fixture_of_size(tmp_path, "b.txt", 3000),
        ]
        planned_per_arm = len(fixtures) * 3
        baseline_done = [("baseline", "a", 1), ("baseline", "a", 2)]
        candidate_done = [("candidate", "b", 3)]
        full = self._estimate(tmp_path, fixtures)

        resumed = self._estimate(
            tmp_path, fixtures, completed=[*baseline_done, *candidate_done]
        )

        baseline_share = (planned_per_arm - len(baseline_done)) / planned_per_arm
        candidate_share = (planned_per_arm - len(candidate_done)) / planned_per_arm
        assert resumed.cost_usd_for_arm("baseline") == pytest.approx(
            full.cost_usd_for_arm("baseline") * baseline_share
        )
        assert resumed.cost_usd_for_arm("candidate") == pytest.approx(
            full.cost_usd_for_arm("candidate") * candidate_share
        )
        assert resumed.per_trial_usd("baseline") == pytest.approx(
            full.per_trial_usd("baseline")
        )

    def test_a_completed_key_outside_the_plan_prices_nothing_off(self, tmp_path):
        fixtures = [_file_fixture_of_size(tmp_path, "a.txt", 3000)]
        outside = [("baseline", "unplanned", 1), ("baseline", "a", 99)]

        resumed = self._estimate(tmp_path, fixtures, completed=outside)

        full = self._estimate(tmp_path, fixtures)
        assert resumed.cost_usd_for_arm("baseline") == full.cost_usd_for_arm("baseline")

    def test_directory_fixture_counts_the_summed_size_of_its_files(self, tmp_path):
        directory = tmp_path / "d" / "service"
        (directory / "src").mkdir(parents=True)
        (directory / "a.txt").write_bytes(b"x" * 1000)
        (directory / "src" / "b.txt").write_bytes(b"x" * 2000)
        as_directory = fixture_resolution.ResolvedFixture(
            "service", directory, fixture_resolution.FixtureKind.DIRECTORY, False
        )
        (tmp_path / "f").mkdir()
        as_file = _file_fixture_of_size(tmp_path / "f", "service", 3000)

        assert self._estimate(
            tmp_path, [as_directory]
        ).estimated_total_usd == pytest.approx(
            self._estimate(tmp_path, [as_file]).estimated_total_usd
        )

    def test_per_trial_estimate_is_the_arm_estimate_over_its_planned_trials(
        self, tmp_path
    ):
        fixtures = [
            _file_fixture_of_size(tmp_path, "a.txt", 3000),
            _file_fixture_of_size(tmp_path, "b.txt", 3000),
        ]

        result = self._estimate(tmp_path, fixtures, trials=3)

        assert result.total_trials_per_arm == 2 * 3
        assert result.per_trial_usd("baseline") == pytest.approx(0.06 / (2 * 3))

    def test_unpriced_model_is_refused_naming_the_model_and_its_arm(self, tmp_path):
        fixtures = [_file_fixture_of_size(tmp_path, "a.txt", 3000)]
        arms = [_priced_arm("baseline", "sonnet"), _priced_arm("candidate", "opus")]

        with pytest.raises(UsageError) as excinfo:
            self._estimate(tmp_path, fixtures, arms)

        message = str(excinfo.value)
        assert "'opus' (candidate arm)" in message
        assert "sonnet" not in message
        assert "model-pricing.json" in message

    def test_empty_pricing_table_refuses_every_model(self, tmp_path):
        fixtures = [_file_fixture_of_size(tmp_path, "a.txt", 3000)]

        with pytest.raises(UsageError) as excinfo:
            self._estimate(tmp_path, fixtures, pricing_table={})

        assert "'sonnet' (baseline arm), 'haiku' (candidate arm)" in str(excinfo.value)


class TestChargedCost:
    def test_trial_with_a_reported_cost_is_charged_that_cost(self):
        result = trial_result(Outcome.PASS, cost=0.0123)

        assert flat_run_estimate().charged_usd(BASELINE_LABEL, result) == 0.0123

    def test_trial_with_no_reported_cost_is_charged_its_arms_per_trial_estimate(self):
        result = trial_result(Outcome.CLI_ERROR, cost=0.0, cost_reported=False)
        run_estimate = estimate.RunEstimate(
            by_arm=((BASELINE_LABEL, 0.06), (CANDIDATE_LABEL, 0.015)),
            total_trials_per_arm=3,
        )

        assert run_estimate.charged_usd(CANDIDATE_LABEL, result) == pytest.approx(0.005)


class TestArtifactEstimate:
    def test_artifact_records_each_arms_estimated_cost(self, world):
        stub = passing_stub(world)

        cli(world, stub, *SCOUT_HAIKU_ARGS, "--trials", str(SCOUT_TRIALS))

        written = read_artifact(world)
        assert arm_block(written, BASELINE_LABEL)[
            "estimated_cost_usd"
        ] == pytest.approx(BASELINE_TWO_ARM_ESTIMATE)
        assert arm_block(written, CANDIDATE_LABEL)[
            "estimated_cost_usd"
        ] == pytest.approx(CANDIDATE_TWO_ARM_ESTIMATE)


class TestPricedPerTrial:
    def test_each_arm_costs_its_per_trial_price_times_the_trials_it_plans(self):
        priced = estimate.RunEstimate(
            by_arm=(("a", 1.0), ("b", 2.0)),
            total_trials_per_arm=4,
            trials_by_arm=(("b", 2),),
        ).priced_per_trial({"a": 0.5, "b": 3.0})

        # a plans the 4 trials every arm does unless listed; b plans 2.
        assert priced.by_arm == (("a", 2.0), ("b", 6.0))
        assert priced.estimated_total_usd == 8.0
