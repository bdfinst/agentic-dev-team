"""Build the run artifact and read it back; both directions are pure.

`build_artifact` turns run data into a JSON-ready dict, `read_artifact` turns a
built dict into typed trial records, and `merge_resumed` joins the dict of an
earlier run with the one that finished it. No clock, git, random or file access
happens here; the CLI supplies those and the artifact store does the write. The
schema is the one the A/B harness contract defines.
"""

from __future__ import annotations

import dataclasses
import hashlib
from collections.abc import Collection, Iterable, Mapping, Sequence

from .arm import BASELINE_LABEL
from .arm_totals import ArmTotals, compute_arm_totals
from .eligibility import graded_counts_justify_tier_change, tier_change_eligible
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


def prompt_sha256(text: str) -> str:
    """The SHA-256 of a system prompt's text, which the artifact records to detect an edited prompt."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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
        "prompt_sha256": None if arm.prompt is None else prompt_sha256(arm.prompt.text),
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
    return _pick_model_id(
        (r.model_id for r in results), (r.model_id_note for r in results)
    )


def _pick_model_id(
    model_ids: Iterable[str | None], notes: Iterable[str | None]
) -> tuple[str | None, str | None]:
    """The one model ID among `model_ids`, or None and the reason there is not one.

    `notes` are tried in order when no ID was reported.
    """
    reported = sorted({model_id for model_id in model_ids if model_id is not None})
    if len(reported) == 1:
        return reported[0], None
    if len(reported) > 1:
        return None, f"trials reported several model IDs: {', '.join(reported)}"
    return None, next((note for note in notes if note), "no trial reported a model ID")


# The trial kinds in which the grader reached a verdict on the answer.
GRADED_KINDS = frozenset({TrialKind.MATCH, TrialKind.MISS})
# What `merge_resumed` reads from the run and from each arm; `read_artifact` requires them.
_MERGED_RUN_KEYS = ("created", "git_sha")
_MERGED_ARM_KEYS = (
    "model_id",
    "model_id_note",
    "session_config",
    "estimated_cost_usd",
    "estimated_judge_cost_usd",
)


class ArtifactSchemaError(ValueError):
    """An artifact was written under a schema version this reader does not read."""


@dataclasses.dataclass(frozen=True)
class TrialRecord:
    """One trial: where it ran, how it came out, and what it cost.

    `trial_index` is 1-based within the arm's trials on the case. The reason is
    set exactly for a harness error. `matched_severity` is the severity of the
    agent's finding that satisfied the expected one, set by a matched
    `finding_ids` trial whose finding names one. `cost_reported` is false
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

    @property
    def finished(self) -> bool:
        """Matched or missed and not replaced: a trial a resumed run does not run again."""
        return self.kind in GRADED_KINDS and not self.superseded

    def __post_init__(self) -> None:
        is_error = self.kind is TrialKind.HARNESS_ERROR
        if is_error != (self.harness_error_reason is not None):
            raise ValueError(
                f"trial {self.arm}/{self.case_id}/{self.trial_index}: a reason is "
                f"set exactly for a harness error, got kind {self.kind.value!r} "
                f"and reason {self.harness_error_reason!r}"
            )


@dataclasses.dataclass(frozen=True)
class ArmRecord:
    """One arm as configured, with what its trials were charged and how its finished trials came out.

    `charged_usd` is the cost of the trials that reported one plus the estimate
    for those that did not; an arm with no totals (a view of another arm's
    trials) is charged nothing. `prompt_sha256` is the SHA-256 of the system
    prompt text, `None` for an arm without a prompt or an artifact written before
    it was recorded. `finished_outcomes` are the outcomes of the trials
    that matched or missed and were not replaced, in run order.
    """

    label: str
    model: str
    effort: str
    prompt_source: str | None
    prompt_sha256: str | None
    charged_usd: float
    finished_outcomes: tuple[Outcome, ...]


@dataclasses.dataclass(frozen=True)
class RunArtifact:
    """The trials and arms of one run, and whether it ended before every planned trial ran.

    `clean_cases` are the cases that expect no finding.
    """

    run_id: str
    incomplete: bool
    trials: tuple[TrialRecord, ...]
    arms: tuple[ArmRecord, ...] = ()
    clean_cases: frozenset[str] = frozenset()


def read_artifact(raw: Mapping) -> RunArtifact:
    """Read a built artifact's trials and arms into typed records.

    Raises:
        ArtifactSchemaError: the artifact's schema version is not `SCHEMA_VERSION`.
        KeyError: the artifact lacks a key a reader needs, among them the ones
            `merge_resumed` joins.
    """
    version = raw.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ArtifactSchemaError(
            f"artifact has schema version {version!r}; this reader reads {SCHEMA_VERSION}"
        )
    _require_keys(raw, _MERGED_RUN_KEYS)
    return RunArtifact(
        run_id=raw["run_id"],
        incomplete=raw["status"] == RunStatus.INCOMPLETE.value,
        trials=tuple(
            _trial_record(trial)
            for arm in raw["arms"]
            for fixture in arm["fixtures"]
            for trial in fixture["trials"]
        ),
        arms=tuple(_arm_record(arm) for arm in raw["arms"]),
        clean_cases=frozenset(
            fixture["stem"]
            for arm in raw["arms"]
            for fixture in arm["fixtures"]
            if fixture["expected_clean"]
        ),
    )


def _require_keys(mapping: Mapping, keys: Sequence[str]) -> None:
    for key in keys:
        mapping[key]  # a missing key raises KeyError


def _arm_record(arm: Mapping) -> ArmRecord:
    _require_keys(arm, _MERGED_ARM_KEYS)
    totals = arm["totals"]
    for fixture in arm["fixtures"]:
        _require_keys(fixture, ("stem", "expected_clean"))
    return ArmRecord(
        label=arm["label"],
        model=arm["model"],
        effort=arm["effort"],
        prompt_source=arm["prompt_source"],
        prompt_sha256=arm.get("prompt_sha256"),
        charged_usd=0.0
        if totals is None
        else totals["actual_cost_usd"] + totals["unreported_trials_estimate_usd"],
        finished_outcomes=tuple(
            Outcome(trial["outcome"])
            for fixture in arm["fixtures"]
            for trial in fixture["trials"]
            if _trial_record(trial).finished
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


def merge_resumed(
    previous: dict,
    data: dict,
    grading: AgentGrading,
    planned_pairs: Collection[tuple[str, str]],
) -> dict:
    """One artifact holding the trials of an earlier run and of the run that finished it.

    A harness-error trial the later run ran again stays, marked `superseded`,
    beside its replacement. Totals add up everything either run did, superseded
    trials included, since they were paid for, and so do the estimates. The
    original creation time and commit stay. `tier_change_eligible` is worked out
    again from the graded trials of both runs over `planned_pairs`.
    """
    later = {arm["label"]: arm for arm in data["arms"]}
    arms = [_merge_arm(arm, later.pop(arm["label"], None)) for arm in previous["arms"]]
    arms = [*arms, *later.values()]
    return {
        **data,
        "created": previous["created"],
        "git_sha": previous["git_sha"],
        "tier_change_eligible": _merged_tier_change_eligible(
            arms, grading, planned_pairs
        ),
        "arms": arms,
    }


def _merged_tier_change_eligible(
    arms: Sequence[dict],
    grading: AgentGrading,
    planned_pairs: Collection[tuple[str, str]],
) -> bool:
    graded = {
        (arm["label"], fixture["stem"]): sum(
            1 for trial in fixture["trials"] if _kind(trial) in GRADED_KINDS
        )
        for arm in arms
        for fixture in arm["fixtures"]
    }
    return graded_counts_justify_tier_change(graded, planned_pairs, grading)


def _kind(trial: Mapping) -> TrialKind:
    return trial_kind(Outcome(trial["outcome"]))


def _merge_arm(earlier: dict, later: dict | None) -> dict:
    if later is None:
        return earlier
    later_fixtures = {fixture["stem"]: fixture for fixture in later["fixtures"]}
    fixtures = [
        _merge_fixture(fixture, later_fixtures.pop(fixture["stem"], None))
        for fixture in earlier["fixtures"]
    ]
    model_id, note = _pick_model_id(
        [earlier["model_id"], later["model_id"]],
        [later["model_id_note"], earlier["model_id_note"]],
    )
    return {
        **later,
        "model_id": model_id,
        "model_id_note": note,
        "session_config": later["session_config"] or earlier["session_config"],
        "estimated_cost_usd": earlier["estimated_cost_usd"]
        + later["estimated_cost_usd"],
        "estimated_judge_cost_usd": earlier["estimated_judge_cost_usd"]
        + later["estimated_judge_cost_usd"],
        "fixtures": [*fixtures, *later_fixtures.values()],
        "totals": _summed(earlier["totals"], later["totals"]),
    }


def _merge_fixture(earlier: dict, later: dict | None) -> dict:
    if later is None:
        return earlier
    rerun = {trial["trial_index"] for trial in later["trials"]}
    kept = [
        {**trial, SUPERSEDED_KEY: True}
        if trial["trial_index"] in rerun and _kind(trial) is TrialKind.HARNESS_ERROR
        else trial
        for trial in earlier["trials"]
    ]
    return {
        **later,
        "trials": sorted(
            [*kept, *later["trials"]],
            key=lambda trial: (
                trial["trial_index"],
                not trial.get(SUPERSEDED_KEY, False),
            ),
        ),
    }


def _summed(earlier: dict, later: dict) -> dict:
    return {key: earlier[key] + later[key] for key in later}
