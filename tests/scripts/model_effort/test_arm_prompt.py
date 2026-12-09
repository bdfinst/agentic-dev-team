"""Each arm carries its own system prompt, and a written artifact reads back as typed trial records."""

from __future__ import annotations

import dataclasses

import pytest
from ab_constants import PASS_VERDICT, SONNET_MODEL_ID
from ab_results import (
    READ_ONLY_PROFILE,
    arm_run_of,
    flat_run_estimate,
    run_metadata,
    trial_result,
)
from ab_stub_claude import StubClaude, flag_value, verdict_call
from model_effort import artifact, estimate, execution, runner
from model_effort.arm import Arm
from model_effort.outcome import Outcome
from model_effort.run_status import AbortReason
from model_effort.run_types import TrialSettings
from model_effort.trial_count import TrialCount

ARM_PROMPTS = {
    "generalist": ("You review everything.", "prompts/generalist.md"),
    "narrow": ("You review one thing.", "prompts/narrow.md"),
    "lens": ("You are the lens.", "agents/lens.md"),
}
TIMEOUT_SECONDS = 30
ARM_COST_USD = 0.1


def _estimate(trials_per_arm: int) -> estimate.RunEstimate:
    return estimate.RunEstimate(
        by_arm=tuple((label, ARM_COST_USD) for label in ARM_PROMPTS),
        total_trials_per_arm=trials_per_arm,
        arm_count=len(ARM_PROMPTS),
    )


def _three_prompt_plan(scout_plan):
    arms = tuple(
        Arm(label, "haiku", "low", system_prompt=prompt, prompt_source=source)
        for label, (prompt, source) in ARM_PROMPTS.items()
    )
    return dataclasses.replace(scout_plan, arms=arms)


def test_each_arms_trials_are_given_that_arms_own_system_prompt(world, scout_plan):
    stub = StubClaude(world.stub_dir, **verdict_call(PASS_VERDICT, SONNET_MODEL_ID))
    planned = _three_prompt_plan(scout_plan)
    arm_of_call: list[str] = []

    def run_trial(fixture, config, timeout):
        arm_of_call.append(config.arm.label)
        return runner.run_trial(fixture, config, timeout)

    execution.run_trials(
        planned,
        TrialSettings(TrialCount(1, "test"), TIMEOUT_SECONDS, str(stub.path)),
        _estimate(1),
        run_trial=run_trial,
    )

    prompt_of_call = [
        flag_value(call["argv"], "--system-prompt") for call in stub.calls
    ]
    assert prompt_of_call == [ARM_PROMPTS[label][0] for label in arm_of_call]
    assert set(prompt_of_call) == {prompt for prompt, _ in ARM_PROMPTS.values()}


def test_the_artifact_records_each_arms_prompt_source():
    runs = [
        dataclasses.replace(
            arm_run_of(label, [trial_result(Outcome.PASS)]),
            arm=Arm(label, "haiku", "high", prompt, source),
        )
        for label, (prompt, source) in ARM_PROMPTS.items()
    ]

    built = artifact.build_artifact(
        run_metadata(), runs, _estimate(1), READ_ONLY_PROFILE, None
    )

    assert {arm["label"]: arm["prompt_source"] for arm in built["arms"]} == {
        label: source for label, (_, source) in ARM_PROMPTS.items()
    }


def _record_runs():
    """One arm over two cases: a match, a miss, and a timed-out trial with its reason."""
    match = trial_result(Outcome.PASS, cost=0.25, wall_clock_s=12.5)
    match = dataclasses.replace(match, matched_severity="error")
    miss = trial_result(Outcome.GRADED_FAIL, cost=0.5, wall_clock_s=7.0)
    timeout = dataclasses.replace(
        trial_result(Outcome.TIMEOUT, cost=0.0, wall_clock_s=30.0),
        error="trial exceeded the time limit",
    )
    return [arm_run_of("lens", [match, miss, timeout])]


def test_read_artifact_returns_every_trial_record_field_the_writer_emitted():
    built = artifact.build_artifact(
        run_metadata(), _record_runs(), _estimate(3), READ_ONLY_PROFILE, None
    )

    read = artifact.read_artifact(built)

    assert read.incomplete is False
    assert read.trials == (
        artifact.TrialRecord(
            "lens", "f", 1, artifact.TrialKind.MATCH, None, "error", 0.25, 12.5
        ),
        artifact.TrialRecord(
            "lens", "f", 2, artifact.TrialKind.MISS, None, None, 0.5, 7.0
        ),
        artifact.TrialRecord(
            "lens",
            "f",
            3,
            artifact.TrialKind.HARNESS_ERROR,
            "trial exceeded the time limit",
            None,
            0.0,
            30.0,
        ),
    )


def test_read_artifact_flags_a_run_that_ended_early_as_incomplete():
    built = artifact.build_artifact(
        run_metadata(),
        _record_runs(),
        _estimate(3),
        READ_ONLY_PROFILE,
        AbortReason.INTERRUPT,
    )

    assert artifact.read_artifact(built).incomplete is True


@pytest.mark.parametrize("version", [artifact.SCHEMA_VERSION + 1, None])
def test_read_artifact_refuses_an_artifact_of_another_schema_version(version):
    built = artifact.build_artifact(
        run_metadata(), _record_runs(), _estimate(3), READ_ONLY_PROFILE, None
    )
    built = {**built, "schema_version": version}

    with pytest.raises(artifact.ArtifactSchemaError, match="schema version"):
        artifact.read_artifact(built)


def test_each_trial_records_the_wall_clock_seconds_it_took(world, scout_plan):
    stub = StubClaude(world.stub_dir, **verdict_call(PASS_VERDICT, SONNET_MODEL_ID))
    ticks = iter(range(0, 1000, 5))  # every reading is 5 s after the last

    result = execution.run_trials(
        scout_plan,
        TrialSettings(TrialCount(1, "test"), TIMEOUT_SECONDS, str(stub.path)),
        flat_run_estimate(),
        run_trial=runner.run_trial,
        clock=lambda: next(ticks),
    )

    seconds = {
        trial.wall_clock_s
        for arm_run in result.arm_runs
        for fixture in arm_run.fixture_trials
        for trial in fixture.results
    }
    assert seconds == {5}
