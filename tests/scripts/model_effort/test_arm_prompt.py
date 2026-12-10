"""Each arm carries its own system prompt, and a written artifact reads back as typed trial records."""

from __future__ import annotations

import dataclasses
import hashlib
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
from model_effort import (
    artifact,
    artifact_read,
    artifact_schema,
    estimate,
    execution,
    invocation,
    runner,
)
from model_effort.agent_spec import AgentSpec
from model_effort.arm import BASELINE_LABEL, CANDIDATE_LABEL, Arm, SystemPrompt
from model_effort.fixtures import FixtureKind
from model_effort.outcome import GRADED_OUTCOMES, Outcome, TrialKind, trial_kind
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
        Arm(label, "haiku", "low", SystemPrompt(prompt, source))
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
            arm=Arm(label, "haiku", "high", SystemPrompt(prompt, source)),
        )
        for label, (prompt, source) in ARM_PROMPTS.items()
    ]

    built = artifact.build_artifact(
        run_metadata(), runs, _estimate(1), READ_ONLY_PROFILE, None
    )

    assert {arm["label"]: arm["prompt_source"] for arm in built["arms"]} == {
        label: source for label, (_, source) in ARM_PROMPTS.items()
    }


def test_the_artifact_records_a_hash_of_each_arms_prompt_text():
    runs = [
        dataclasses.replace(
            arm_run_of(label, [trial_result(Outcome.PASS)]),
            arm=Arm(label, "haiku", "high", SystemPrompt(prompt, source)),
        )
        for label, (prompt, source) in ARM_PROMPTS.items()
    ]

    built = artifact.build_artifact(
        run_metadata(), runs, _estimate(1), READ_ONLY_PROFILE, None
    )

    assert {arm["label"]: arm["prompt_sha256"] for arm in built["arms"]} == {
        label: hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        for label, (prompt, _) in ARM_PROMPTS.items()
    }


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
        SystemPrompt("You scout.", "plugins/dev-team/agents/scout.md"),
    )


def test_an_arm_built_through_the_agent_spec_runs_the_agents_prompt_on_its_own_model():
    agent_file = REPO_ROOT / "plugins" / "dev-team" / "agents" / "scout.md"
    spec = AgentSpec("sonnet", "high", "You scout.", agent_file)

    arm = spec.arm(CANDIDATE_LABEL, "haiku", "low")

    assert (arm.model, arm.effort, arm.prompt) == (
        "haiku",
        "low",
        SystemPrompt("You scout.", "plugins/dev-team/agents/scout.md"),
    )


def test_a_plan_refuses_an_arm_with_no_prompt_naming_the_arm(scout_plan):
    arms = (*scout_plan.arms, Arm("promptless", "haiku", "low"))

    with pytest.raises(ValueError, match="'promptless' has no system prompt"):
        dataclasses.replace(scout_plan, arms=arms)


SHORT_PROMPT = "s" * 100
LONG_PROMPT = "l" * 40_000


def test_the_estimate_sizes_each_arm_from_its_own_prompt(scout_plan):
    arms = (
        Arm("short", "haiku", "low", SystemPrompt(SHORT_PROMPT, "p.md")),
        Arm("long", "haiku", "low", SystemPrompt(LONG_PROMPT, "p.md")),
    )

    run_estimate = estimate.estimate_run(arms, scout_plan.fixtures, 1, TEST_PRICING)

    assert run_estimate.cost_usd_for_arm("short") < run_estimate.cost_usd_for_arm(
        "long"
    )


def _record_runs():
    """One arm over two cases: a match, a miss, and a timed-out trial with its reason."""
    match = trial_result(Outcome.PASS, cost=0.25, wall_clock_s=12.5)
    match = dataclasses.replace(match, matched_severity="error")
    miss = trial_result(Outcome.GRADED_FAIL, cost=0.5, wall_clock_s=7.0)
    timeout = dataclasses.replace(
        trial_result(Outcome.TIMEOUT, cost=0.0, cost_reported=False, wall_clock_s=30.0),
        error="trial exceeded the time limit",
    )
    return [arm_run_of("lens", [match, miss, timeout])]


def _written_and_read(
    runs, abort_reason=None
) -> tuple[dict, artifact_read.RunArtifact]:
    run_estimate = _estimate(3, [run.arm.label for run in runs])
    built = artifact.build_artifact(
        run_metadata(), runs, run_estimate, READ_ONLY_PROFILE, abort_reason
    )
    written = json.loads(json.dumps(built))
    return written, artifact_read.read_artifact(written)


def test_read_artifact_returns_every_trial_record_field_the_writer_emitted():
    _, read = _written_and_read(_record_runs())

    assert read.trials == (
        artifact_read.TrialRecord(
            arm="lens",
            case_id="f",
            trial_index=1,
            kind=TrialKind.MATCH,
            harness_error_reason=None,
            matched_severity="error",
            cost_usd=0.25,
            cost_reported=True,
            wall_clock_s=12.5,
        ),
        artifact_read.TrialRecord(
            arm="lens",
            case_id="f",
            trial_index=2,
            kind=TrialKind.MISS,
            harness_error_reason=None,
            matched_severity=None,
            cost_usd=0.5,
            cost_reported=True,
            wall_clock_s=7.0,
        ),
        artifact_read.TrialRecord(
            arm="lens",
            case_id="f",
            trial_index=3,
            kind=TrialKind.HARNESS_ERROR,
            harness_error_reason="trial exceeded the time limit",
            matched_severity=None,
            cost_usd=0.0,
            cost_reported=False,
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
        TrialKind.HARNESS_ERROR,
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


@pytest.mark.parametrize("version", [artifact_schema.SCHEMA_VERSION + 1, None])
def test_read_artifact_refuses_an_artifact_of_another_schema_version(version):
    written, _ = _written_and_read(_record_runs())

    with pytest.raises(artifact_read.ArtifactSchemaError, match="schema version"):
        artifact_read.read_artifact({**written, "schema_version": version})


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
    planned_trials = len(scout_plan.arms) * len(scout_plan.fixtures)
    assert (
        len(set(elapsed_by_trial.values())) == len(elapsed_by_trial) == planned_trials
    )
    assert recorded == elapsed_by_trial


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (Outcome.PASS, TrialKind.MATCH),
        (Outcome.GRADED_FAIL, TrialKind.MISS),
        *[
            (member, TrialKind.HARNESS_ERROR)
            for member in Outcome
            if member not in GRADED_OUTCOMES
        ],
    ],
)
def test_a_trial_with_no_gradeable_output_is_a_harness_error_never_a_miss(
    outcome, expected
):
    assert trial_kind(outcome) is expected


def _record(kind: TrialKind, reason: str | None) -> artifact_read.TrialRecord:
    return artifact_read.TrialRecord(
        arm="lens",
        case_id="f",
        trial_index=1,
        kind=kind,
        harness_error_reason=reason,
        matched_severity=None,
        cost_usd=0.0,
        cost_reported=True,
        wall_clock_s=0.0,
    )


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        (TrialKind.HARNESS_ERROR, None),
        (TrialKind.MATCH, "unexpected reason"),
        (TrialKind.MISS, "unexpected reason"),
    ],
)
def test_a_record_has_a_reason_exactly_when_it_is_a_harness_error(kind, reason):
    with pytest.raises(ValueError, match="lens/f/1"):
        _record(kind, reason)
