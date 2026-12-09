"""Each arm carries its own system prompt, and a written artifact reads back as typed trial records."""

from __future__ import annotations

import dataclasses
import io
import json
from pathlib import Path

import pytest
from ab_constants import PASS_VERDICT, SONNET_MODEL_ID, TEST_PRICING
from ab_inputs import trial_config
from ab_results import (
    READ_ONLY_PROFILE,
    arm_run_of,
    candidate_arm,
    run_metadata,
    trial_result,
)
from ab_stub_claude import StubClaude, flag_value, verdict_call
from model_effort import artifact, estimate, execution, invocation, runner, session
from model_effort.agent_spec import AgentSpec
from model_effort.arm import BASELINE_LABEL, Arm
from model_effort.fixtures import FixtureKind
from model_effort.outcome import GRADED_OUTCOMES, Outcome
from model_effort.paths import REPO_ROOT
from model_effort.run_status import AbortReason
from model_effort.run_types import ArmRun, FixtureTrials, TrialSettings
from model_effort.trial_count import TrialCount

ARM_PROMPTS = {
    "generalist": ("You review everything.", "prompts/generalist.md"),
    "narrow": ("You review one thing.", "prompts/narrow.md"),
    "lens": ("You are the lens.", "agents/lens.md"),
}
TIMEOUT_SECONDS = 30
ARM_COST_USD = 0.1


def _estimate(trials_per_arm: int, labels=tuple(ARM_PROMPTS)) -> estimate.RunEstimate:
    return estimate.RunEstimate(
        by_arm=tuple((label, ARM_COST_USD) for label in labels),
        total_trials_per_arm=trials_per_arm,
        arm_count=len(labels),
    )


def _plan_with_prompted_arms(scout_plan):
    arms = tuple(
        Arm(label, "haiku", "low", system_prompt=prompt, prompt_source=source)
        for label, (prompt, source) in ARM_PROMPTS.items()
    )
    return dataclasses.replace(scout_plan, arms=arms)


def test_each_arms_trials_are_given_that_arms_own_system_prompt(world, scout_plan):
    stub = StubClaude(world.stub_dir, **verdict_call(PASS_VERDICT, SONNET_MODEL_ID))
    planned = _plan_with_prompted_arms(scout_plan)
    arms_by_call: list[str] = []

    def run_trial(fixture, config, timeout):
        arms_by_call.append(config.arm.label)
        return runner.run_trial(fixture, config, timeout)

    execution.run_trials(
        planned,
        TrialSettings(TrialCount(1, "test"), TIMEOUT_SECONDS, str(stub.path)),
        _estimate(1),
        run_trial=run_trial,
    )

    prompts_by_call = [
        flag_value(call["argv"], "--system-prompt") for call in stub.calls
    ]
    assert prompts_by_call == [ARM_PROMPTS[label][0] for label in arms_by_call]
    assert set(prompts_by_call) == {prompt for prompt, _ in ARM_PROMPTS.values()}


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


def test_an_arm_with_its_own_prompt_keeps_it_and_its_source():
    arm = Arm("lens", "haiku", "low", system_prompt="own", prompt_source="own.md")

    assert arm.with_default_prompt("default", "default.md") == arm


def test_an_arm_with_no_prompt_takes_the_given_prompt_and_source():
    arm = Arm("lens", "haiku", "low")

    filled = arm.with_default_prompt("default", "default.md")

    assert (filled.system_prompt, filled.prompt_source) == ("default", "default.md")


def test_an_arm_with_a_prompt_but_no_source_gets_the_given_source():
    arm = Arm("lens", "haiku", "low", system_prompt="own")

    filled = arm.with_default_prompt("default", "default.md")

    assert (filled.system_prompt, filled.prompt_source) == ("own", "default.md")


def test_an_empty_prompt_is_a_prompt_not_an_unset_one():
    arm = Arm("lens", "haiku", "low", system_prompt="", prompt_source="empty.md")

    assert arm.with_default_prompt("default", "default.md") == arm


def test_building_the_command_for_an_arm_with_no_prompt_names_the_arm():
    config = dataclasses.replace(
        trial_config(claude_bin="claude"), arm=Arm("lens", "haiku", "low")
    )

    with pytest.raises(ValueError, match="'lens' has no system prompt"):
        invocation.build_argv(config, "task")


def test_the_baseline_arm_records_the_agent_files_repo_relative_path():
    agent_file = REPO_ROOT / "plugins" / "dev-team" / "agents" / "scout.md"
    spec = AgentSpec("sonnet", "high", "You scout.", agent_file)

    assert spec.baseline_arm() == Arm(
        BASELINE_LABEL,
        "sonnet",
        "high",
        system_prompt="You scout.",
        prompt_source="plugins/dev-team/agents/scout.md",
    )


SHORT_PROMPT = "s" * 100
LONG_PROMPT = "l" * 40_000


def _estimated_total(planned, prompts, pricing_table=TEST_PRICING) -> float:
    arms = tuple(
        dataclasses.replace(arm, system_prompt=prompt, prompt_source="p.md")
        for arm, prompt in zip(planned.arms, prompts, strict=True)
    )
    settings = TrialSettings(TrialCount(1, "test"), TIMEOUT_SECONDS, "claude")
    console = session.Console(
        io.StringIO(), lambda: False, io.StringIO(), io.StringIO()
    )
    return session.estimate_and_echo(
        dataclasses.replace(planned, arms=arms),
        settings,
        None,
        pricing_table,
        console,
    ).estimated_total_usd


def test_the_estimate_sizes_every_arm_from_the_longest_arm_prompt(world, scout_plan):
    all_short = _estimated_total(scout_plan, [SHORT_PROMPT, SHORT_PROMPT])
    long_first = _estimated_total(scout_plan, [LONG_PROMPT, SHORT_PROMPT])
    long_last = _estimated_total(scout_plan, [SHORT_PROMPT, LONG_PROMPT])
    all_long = _estimated_total(scout_plan, [LONG_PROMPT, LONG_PROMPT])

    assert all_short < long_first
    assert long_first == long_last == all_long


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


def _written_and_read(runs, abort_reason=None) -> tuple[dict, artifact.RunArtifact]:
    run_estimate = _estimate(3, [run.arm.label for run in runs])
    built = artifact.build_artifact(
        run_metadata(), runs, run_estimate, READ_ONLY_PROFILE, abort_reason
    )
    written = json.loads(json.dumps(built))
    return written, artifact.read_artifact(written)


def test_read_artifact_returns_every_trial_record_field_the_writer_emitted():
    _, read = _written_and_read(_record_runs())

    assert read.trials == (
        artifact.TrialRecord(
            arm="lens",
            case_id="f",
            trial_index=1,
            kind=artifact.TrialKind.MATCH,
            harness_error_reason=None,
            matched_severity="error",
            cost_usd=0.25,
            wall_clock_s=12.5,
        ),
        artifact.TrialRecord(
            arm="lens",
            case_id="f",
            trial_index=2,
            kind=artifact.TrialKind.MISS,
            harness_error_reason=None,
            matched_severity=None,
            cost_usd=0.5,
            wall_clock_s=7.0,
        ),
        artifact.TrialRecord(
            arm="lens",
            case_id="f",
            trial_index=3,
            kind=artifact.TrialKind.HARNESS_ERROR,
            harness_error_reason="trial exceeded the time limit",
            matched_severity=None,
            cost_usd=0.0,
            wall_clock_s=30.0,
        ),
    )


def test_a_run_that_finished_reads_back_as_complete():
    _, read = _written_and_read(_record_runs())

    assert read.incomplete is False


def test_read_artifact_flags_a_run_that_ended_early_as_incomplete():
    _, read = _written_and_read(_record_runs(), AbortReason.INTERRUPT)

    assert read.incomplete is True


@pytest.mark.parametrize(
    "outcome", [member for member in Outcome if member not in GRADED_OUTCOMES]
)
def test_every_trial_that_could_not_be_graded_reads_back_as_a_harness_error(outcome):
    failed = dataclasses.replace(
        trial_result(outcome), error=f"{outcome.value} happened"
    )

    _, read = _written_and_read([arm_run_of("lens", [failed])])

    (record,) = read.trials
    assert (record.kind, record.harness_error_reason) == (
        artifact.TrialKind.HARNESS_ERROR,
        f"{outcome.value} happened",
    )


def _arm_run_over(label: str, stems: list[str], trials_per_case: int) -> ArmRun:
    return ArmRun(
        arm=candidate_arm(label),
        trials_per_fixture=trials_per_case,
        fixture_trials=[
            FixtureTrials(
                stem=stem,
                kind=FixtureKind.FILE,
                expected_clean=False,
                results=[trial_result(Outcome.PASS)] * trials_per_case,
            )
            for stem in stems
        ],
    )


def test_each_record_names_its_arm_case_and_one_based_trial_index():
    runs = [_arm_run_over(label, ["case-a", "case-b"], 2) for label in ("one", "two")]

    _, read = _written_and_read(runs)

    assert [(r.arm, r.case_id, r.trial_index) for r in read.trials] == [
        (label, case, index)
        for label in ("one", "two")
        for case in ("case-a", "case-b")
        for index in (1, 2)
    ]


def test_the_written_trials_store_their_own_arm_case_and_index():
    written, _ = _written_and_read([_arm_run_over("one", ["case-a"], 2)])

    trials = written["arms"][0]["fixtures"][0]["trials"]
    assert [(t["arm"], t["case_id"], t["trial_index"]) for t in trials] == [
        ("one", "case-a", 1),
        ("one", "case-a", 2),
    ]


@pytest.mark.parametrize("version", [artifact.SCHEMA_VERSION + 1, None])
def test_read_artifact_refuses_an_artifact_of_another_schema_version(version):
    written, _ = _written_and_read(_record_runs())

    with pytest.raises(artifact.ArtifactSchemaError, match="schema version"):
        artifact.read_artifact({**written, "schema_version": version})


CLOCK_STEP_SECONDS = 2.5


def test_each_trial_records_the_wall_clock_seconds_it_took(world, scout_plan):
    stub = StubClaude(world.stub_dir, **verdict_call(PASS_VERDICT, SONNET_MODEL_ID))
    now = [0.0]
    elapsed_by_trial: dict[tuple[str, str], float] = {}

    def slow_trial(fixture: Path, config, timeout):
        # The n-th trial takes n steps, so every trial's duration differs.
        elapsed = CLOCK_STEP_SECONDS * (len(elapsed_by_trial) + 1)
        elapsed_by_trial[(config.arm.label, fixture.stem)] = elapsed
        now[0] += elapsed
        return runner.run_trial(fixture, config, timeout)

    result = execution.run_trials(
        scout_plan,
        TrialSettings(TrialCount(1, "test"), TIMEOUT_SECONDS, str(stub.path)),
        _estimate(1),
        run_trial=slow_trial,
        clock=lambda: now[0],
    )

    recorded = {
        (arm_run.arm.label, fixture.stem): fixture.results[0].wall_clock_s
        for arm_run in result.arm_runs
        for fixture in arm_run.fixture_trials
    }
    assert len(set(elapsed_by_trial.values())) == len(elapsed_by_trial) == 4
    assert recorded == elapsed_by_trial
