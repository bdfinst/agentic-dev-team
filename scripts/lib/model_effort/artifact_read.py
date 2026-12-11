"""Read a built run artifact back into typed trial and arm records; pure."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence

from .artifact_schema import (
    GRADED_KINDS,
    MERGED_ARM_KEYS,
    MERGED_RUN_KEYS,
    SCHEMA_VERSION,
    SUPERSEDED_KEY,
)
from .outcome import Outcome, TrialKind, trial_kind
from .run_status import RunStatus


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
    _require_keys(raw, MERGED_RUN_KEYS)
    read_arms = [_read_arm(arm) for arm in raw["arms"]]
    return RunArtifact(
        run_id=raw["run_id"],
        incomplete=raw["status"] == RunStatus.INCOMPLETE.value,
        trials=tuple(trial for _arm, trials in read_arms for trial in trials),
        arms=tuple(arm for arm, _trials in read_arms),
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


def _read_arm(arm: Mapping) -> tuple[ArmRecord, list[TrialRecord]]:
    """The arm and its trials, each trial parsed once."""
    _require_keys(arm, MERGED_ARM_KEYS)
    totals = arm["totals"]
    for fixture in arm["fixtures"]:
        _require_keys(fixture, ("stem", "expected_clean"))
    raw_trials = [trial for fixture in arm["fixtures"] for trial in fixture["trials"]]
    trials = [_trial_record(trial) for trial in raw_trials]
    record = ArmRecord(
        label=arm["label"],
        model=arm["model"],
        effort=arm["effort"],
        prompt_source=arm["prompt_source"],
        prompt_sha256=arm.get("prompt_sha256"),
        charged_usd=0.0
        if totals is None
        else totals["actual_cost_usd"] + totals["unreported_trials_estimate_usd"],
        finished_outcomes=tuple(
            Outcome(raw["outcome"])
            for raw, trial in zip(raw_trials, trials, strict=True)
            if trial.finished
        ),
    )
    return record, trials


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
