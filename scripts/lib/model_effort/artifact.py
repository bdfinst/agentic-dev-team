"""Build the run artifact and read it back; both directions are pure.

`build_artifact` turns run data into a JSON-ready dict and `read_artifact` turns
a built dict into typed trial records. No clock, git, random or file access
happens here; the CLI supplies those and the artifact store does the write. The
schema is the one the A/B harness contract defines.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection, Mapping, Sequence

from .arm import BASELINE_LABEL
from .arm_totals import ArmTotals, compute_arm_totals
from .eligibility import tier_change_eligible
from .estimate import RunEstimate
from .grader_config import DEFAULT_GRADING, AgentGrading
from .outcome import Outcome, TrialKind, TrialResult, trial_kind
from .paths import relative_to_repo
from .run_status import AbortReason, RunStatus
from .run_types import ArmRun, FixtureTrials, RunMetadata
from .tools import ToolProfile

SCHEMA_VERSION = 1

FIDELITY = "read-only-profile"
SANDBOX_FIDELITY = "sandboxed-write-profile"

STRESS_MODE = "stress"
# Set on a trial record, and only there, when a later run of the trial replaced it.
SUPERSEDED_KEY = "superseded"

CREATED_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def build_artifact(
    metadata: RunMetadata,
    arm_runs: Sequence[ArmRun],
    run_estimate: RunEstimate,
    profile: ToolProfile,
    abort_reason: AbortReason | None,
    grading: AgentGrading = DEFAULT_GRADING,
    fixture_stems: Sequence[str] = (),
    verdict: dict | None = None,
    planned_pairs: Collection[tuple[str, str]] | None = None,
) -> dict:
    """Build the artifact dict, joining each arm's results with its pre-run estimate.

    The status follows from `abort_reason`: incomplete exactly when it is set.

    Both arms record the plan's one tool profile.

    The run-level `session_config` is the baseline arm's, because the baseline
    is the reference configuration; each arm also carries its own.

    `grader` is the agent's grader from the grader map, so a decision row can cite
    it; `judge` names the pinned rubric judge, or is null.

    `tier_change_eligible` says whether the graded trials may move a tier (see
    `tier_change_eligible`); `planned_pairs` names the (arm, fixture) pairs the
    plan runs when arms run different fixtures.

    A stress-matrix run passes its `verdict` (`verdict.verdict_dict`); the
    artifact then records `mode: stress` and the verdict, for the decision
    log's gate to check a row against. An A/B run records neither key.
    """
    arms = [_arm_dict(arm_run, run_estimate, profile) for arm_run in arm_runs]
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": metadata.run_id,
        "status": RunStatus.of(abort_reason).value,
        "abort_reason": abort_reason.value if abort_reason else None,
        "created": metadata.created.strftime(CREATED_TIME_FORMAT),
        "git_sha": metadata.git_sha,
        "agent": metadata.agent,
        "grader": grading.kind.value,
        "judge": _judge_dict(grading),
        "tier_change_eligible": tier_change_eligible(
            arm_runs, grading, fixture_stems, planned_pairs
        ),
        "fidelity": SANDBOX_FIDELITY if grading.sandbox else FIDELITY,
        "knowledge_dir": metadata.knowledge_dir,
        "session_config": _baseline_session_config(arms),
        "arms": arms,
        **({"mode": STRESS_MODE, "verdict": verdict} if verdict is not None else {}),
    }


def _judge_dict(grading: AgentGrading) -> dict | None:
    judge = grading.judge
    if judge is None:
        return None
    return {
        "model": judge.model,
        "effort": judge.effort,
        "rubric": relative_to_repo(judge.rubric_path),
        "criteria": list(judge.criterion_ids),
    }


def _baseline_session_config(arms: Sequence[dict]) -> dict | None:
    for arm in arms:
        if arm["label"] == BASELINE_LABEL:
            return arm["session_config"]
    return None


def _arm_dict(arm_run: ArmRun, run_estimate: RunEstimate, profile: ToolProfile) -> dict:
    arm = arm_run.arm
    totals = compute_arm_totals(arm_run, run_estimate)
    model_id, model_id_note = _resolve_model_id(arm_run)
    return {
        "label": arm.label,
        "model": arm.model,
        "model_id": model_id,
        "model_id_note": model_id_note,
        "effort": arm.effort,
        "prompt_source": None if arm.prompt is None else arm.prompt.source,
        "tools_enabled": list(profile.enabled_tools),
        "tools_withheld": list(profile.withheld_tools),
        "trials_per_fixture": arm_run.trials_per_fixture,
        "estimated_cost_usd": totals.estimated_cost_usd,
        "estimated_judge_cost_usd": totals.estimated_judge_cost_usd,
        "session_config": _first_session_config(arm_run),
        "fixtures": [
            _fixture_dict(arm.label, fixture) for fixture in arm_run.fixture_trials
        ],
        "totals": _totals_dict(totals),
    }


def _fixture_dict(arm_label: str, fixture: FixtureTrials) -> dict:
    return {
        "stem": fixture.stem,
        "kind": fixture.kind.value,
        "expected_clean": fixture.expected_clean,
        "trials": [
            _trial_dict(arm_label, fixture.stem, index, result)
            for index, result in fixture.numbered_results
        ],
    }


def _trial_dict(arm: str, case_id: str, trial_index: int, result: TrialResult) -> dict:
    return {
        "arm": arm,
        "case_id": case_id,
        "trial_index": trial_index,
        "outcome": result.outcome.value,
        "cost_usd": result.reported_cost_usd,
        "cost_reported": result.cost_reported,
        "grader_messages": list(result.grader_messages),
        "error": result.error,
        "judge_cost_usd": result.judge_cost_usd,
        "metrics": None
        if result.metrics is None
        else dataclasses.asdict(result.metrics),
        "wall_clock_s": result.wall_clock_s,
        "matched_severity": result.matched_severity,
    }


def _totals_dict(totals: ArmTotals) -> dict:
    return {
        **{outcome.value: count for outcome, count in totals.outcome_counts.items()},
        "clean_fixture_false_positives": totals.clean_fixture_false_positives,
        "actual_cost_usd": totals.actual_cost_usd,
        "unreported_trials_estimate_usd": totals.unreported_trials_estimate_usd,
        "judge_cost_usd": totals.judge_cost_usd,
    }


def _first_session_config(arm_run: ArmRun) -> dict | None:
    """The arm's session config from its first trial whose stream had an init event."""
    for result in arm_run.results:
        if result.session_config is not None:
            return result.session_config
    return None


def _resolve_model_id(arm_run: ArmRun) -> tuple[str | None, str | None]:
    """One model ID if every trial that reported one agrees; otherwise None and a note."""
    results = arm_run.results
    reported = sorted({r.model_id for r in results if r.model_id is not None})
    if len(reported) == 1:
        return reported[0], None
    if len(reported) > 1:
        return None, f"trials reported several model IDs: {', '.join(reported)}"
    notes = [r.model_id_note for r in results if r.model_id_note]
    return None, notes[0] if notes else "no trial reported a model ID"


class ArtifactSchemaError(ValueError):
    """An artifact was written under a schema version this reader does not read."""


@dataclasses.dataclass(frozen=True)
class TrialRecord:
    """One trial: where it ran, how it came out, and what it cost.

    `trial_index` is 1-based within the arm's trials on the case. The reason is
    set exactly for a harness error. `matched_severity` is the severity of the
    expected finding the trial matched; nothing sets it yet, so it is always
    `None` until the grading steps that record it land. `cost_reported` is false
    when the trial's stream reported no cost, so `cost_usd` of 0.0 is then not a
    measurement. `superseded` marks a harness error a later run of the same trial
    replaced: it stays in the artifact for the record and counts for nothing.
    """

    arm: str
    case_id: str
    trial_index: int
    kind: TrialKind
    harness_error_reason: str | None
    matched_severity: str | None
    cost_usd: float
    cost_reported: bool
    wall_clock_s: float
    superseded: bool = False

    def __post_init__(self) -> None:
        is_error = self.kind is TrialKind.HARNESS_ERROR
        if is_error != (self.harness_error_reason is not None):
            raise ValueError(
                f"trial {self.arm}/{self.case_id}/{self.trial_index}: a reason is "
                f"set exactly for a harness error, got kind {self.kind.value!r} "
                f"and reason {self.harness_error_reason!r}"
            )


@dataclasses.dataclass(frozen=True)
class RunArtifact:
    """The trials of one run, and whether it ended before every planned trial ran."""

    run_id: str
    incomplete: bool
    trials: tuple[TrialRecord, ...]


def read_artifact(raw: Mapping) -> RunArtifact:
    """Read a built artifact's trials into typed records.

    Raises:
        ArtifactSchemaError: the artifact's schema version is not `SCHEMA_VERSION`.
    """
    version = raw.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ArtifactSchemaError(
            f"artifact has schema version {version!r}; this reader reads {SCHEMA_VERSION}"
        )
    return RunArtifact(
        run_id=raw["run_id"],
        incomplete=raw["status"] == RunStatus.INCOMPLETE.value,
        trials=tuple(
            _trial_record(trial)
            for arm in raw["arms"]
            for fixture in arm["fixtures"]
            for trial in fixture["trials"]
        ),
    )


def _trial_record(trial: Mapping) -> TrialRecord:
    kind = trial_kind(Outcome(trial["outcome"]))
    return TrialRecord(
        arm=trial["arm"],
        case_id=trial["case_id"],
        trial_index=trial["trial_index"],
        kind=kind,
        harness_error_reason=trial["error"]
        if kind is TrialKind.HARNESS_ERROR
        else None,
        matched_severity=trial["matched_severity"],
        cost_usd=trial["cost_usd"],
        cost_reported=trial["cost_reported"],
        wall_clock_s=trial["wall_clock_s"],
        superseded=trial.get(SUPERSEDED_KEY, False),
    )
