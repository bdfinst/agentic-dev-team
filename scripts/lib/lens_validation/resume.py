"""Pick up an interrupted lens run from its artifact.

The artifact says which trials are done. A trial that matched or missed is done;
one that ended in a harness error, or never ran, is run again. Resuming finishes
the same artifact in place, so the checks here refuse a run that is no longer the
one the artifact describes.

A run killed before its first trial finished leaves only the empty file reserved
for its artifact. That file reads as a run with no completed trials.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from model_effort.artifact import SUPERSEDED_KEY, read_artifact
from model_effort.errors import UsageError
from model_effort.execution import PriorRun, TrialKey
from model_effort.outcome import Outcome, TrialKind, trial_kind

from .artifact_lock import artifact_lock
from .lens_artifact import META_KEY, SAME_AS_KEY
from .planning import LensPlan

_FINISHED = frozenset({TrialKind.MATCH, TrialKind.MISS})
_UNREADABLE_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)
# What finishing the artifact reads back from the run level and from each arm.
_RUN_KEYS = ("created", "git_sha")
_ARM_KEYS = (
    "model_id",
    "model_id_note",
    "session_config",
    "estimated_cost_usd",
    "estimated_judge_cost_usd",
)


@dataclass(frozen=True)
class RecordedRun:
    """What a lens-validation artifact records of the run it came from."""

    lens: str
    trials_per_case: int
    cases: tuple[str, ...]
    lens_cases: tuple[str, ...]
    grading_lenses: dict[str, str]
    # Arm label to (model, effort, prompt source).
    arms: dict[str, tuple[str, str, str]]


@dataclass(frozen=True)
class Previous:
    """A run's artifact, read for resuming.

    `data` is the artifact without the same-arm view, which is rebuilt on save;
    `recorded` is `None`, and `data` empty, for a reserved placeholder with no
    trial in it. `spent_usd` is what the trials in it were charged,
    `outcomes_by_arm` the outcome of each finished trial, in run order.
    """

    path: Path
    run_id: str
    recorded: RecordedRun | None
    data: dict
    completed: frozenset[TrialKey]
    outcomes_by_arm: dict[str, tuple[Outcome, ...]]
    spent_usd: float

    def prior(self) -> PriorRun:
        """What the earlier session did, for the run that finishes it."""
        return PriorRun(self.completed, self.spent_usd, self.outcomes_by_arm)


@contextmanager
def locked_previous(path: Path, lens: str) -> Iterator[Previous]:
    """Lock the artifact at `path`, then read it; the lock is released on leaving the `with`.

    Raises:
        UsageError: `path` is not a file, another run holds it, or `load_previous` refuses it.
    """
    if not path.is_file():
        raise UsageError(f"cannot resume {path}: it is not a file")
    with artifact_lock(path):
        yield load_previous(path, lens)


def load_previous(path: Path, lens: str) -> Previous:
    """Read the lens-validation artifact at `path`.

    Raises:
        UsageError: the file is not a readable lens-validation artifact of this
            schema, or it is one for another lens.
    """
    try:
        text = path.read_text(encoding="utf-8")
        if not text:
            return Previous(path, path.stem, None, {}, frozenset(), {}, 0.0)
        previous = _parse(path, json.loads(text))
    except _UNREADABLE_ERRORS as error:
        raise UsageError(
            f"cannot resume {path}: it is not a readable lens-validation artifact "
            f"({type(error).__name__}: {error})"
        ) from error
    if previous.recorded is not None and previous.recorded.lens != lens:
        raise UsageError(
            f"cannot resume {path}: it validates lens {previous.recorded.lens!r}, "
            f"not {lens!r}"
        )
    return previous


def _parse(path: Path, data: dict) -> Previous:
    meta = data[META_KEY]
    own_arms = [arm for arm in data["arms"] if SAME_AS_KEY not in arm]
    run = read_artifact({**data, "arms": own_arms})
    trials_per_case = meta["trials_per_case"]
    if not isinstance(trials_per_case, int) or trials_per_case < 1:
        raise ValueError(f"trials_per_case is {trials_per_case!r}")
    _require_keys(data, _RUN_KEYS)
    for arm in own_arms:
        _require_keys(arm, _ARM_KEYS)
        for fixture in arm["fixtures"]:
            _require_keys(fixture, ("stem",))
    recorded = RecordedRun(
        lens=str(meta["lens"]),
        trials_per_case=trials_per_case,
        cases=_strings(meta["cases"]),
        lens_cases=_strings(meta["lens_cases"]),
        grading_lenses={
            str(stem): str(lens) for stem, lens in meta["grading_lenses"].items()
        },
        arms={
            arm["label"]: (arm["model"], arm["effort"], arm["prompt_source"])
            for arm in own_arms
        },
    )
    return Previous(
        path=path,
        run_id=run.run_id,
        recorded=recorded,
        data={**data, "arms": own_arms},
        completed=frozenset(
            (trial.arm, trial.case_id, trial.trial_index)
            for trial in run.trials
            if trial.kind in _FINISHED and not trial.superseded
        ),
        outcomes_by_arm={
            arm["label"]: tuple(
                Outcome(trial["outcome"])
                for fixture in arm["fixtures"]
                for trial in fixture["trials"]
                if trial_kind(Outcome(trial["outcome"])) in _FINISHED
                and not trial.get(SUPERSEDED_KEY, False)
            )
            for arm in own_arms
        },
        spent_usd=sum(
            arm["totals"]["actual_cost_usd"]
            + arm["totals"]["unreported_trials_estimate_usd"]
            for arm in own_arms
        ),
    )


def _require_keys(mapping: dict, keys: tuple[str, ...]) -> None:
    for key in keys:
        mapping[key]  # a missing key raises KeyError, which the caller reports


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"expected a list of strings, got {value!r}")
    return tuple(value)


def refuse_changed_run(previous: Previous, run: LensPlan) -> None:
    """Refuse a plan that is not the run `previous` describes, or that has nothing left to run.

    A placeholder describes nothing, so any plan fits it.

    Raises:
        UsageError: the cases, the lens's own cases, a case's grading lens, or an
            arm's model, effort or prompt source differ from the artifact's, or
            every planned trial is finished.
    """
    recorded = previous.recorded
    if recorded is not None:
        changes = _changes(recorded, run)
        if changes:
            raise UsageError(
                f"cannot resume {previous.path}: {'; '.join(changes)}. Restore them, "
                "or start a new run"
            )
    if not run.planned_keys() - previous.completed:
        raise UsageError(
            f"nothing to resume: every trial in {previous.path} matched or missed"
        )


def _changes(recorded: RecordedRun, run: LensPlan) -> list[str]:
    changes = []
    if run.cases.stems != recorded.cases:
        changes.append(
            f"the cases changed (artifact: {', '.join(recorded.cases)}; "
            f"now: {', '.join(run.cases.stems)})"
        )
    own_stems = tuple(sorted(run.cases.lens_stems))
    if own_stems != recorded.lens_cases:
        changes.append(
            f"the lens's own cases changed (artifact: {', '.join(recorded.lens_cases)}; "
            f"now: {', '.join(own_stems)})"
        )
    grading_lenses = {case.stem: case.grading_lens for case in run.cases.cases}
    regraded = sorted(
        stem
        for stem in grading_lenses.keys() & recorded.grading_lenses.keys()
        if grading_lenses[stem] != recorded.grading_lenses[stem]
    )
    if regraded:
        changes.append(f"the lens that grades a case changed ({', '.join(regraded)})")
    planned = {
        arm.label: (arm.model, arm.effort, arm.require_prompt().source)
        for arm in run.plan.arms
    }
    if planned != recorded.arms:
        changes.append(
            "an arm's model, effort or prompt source changed "
            f"(artifact: {recorded.arms}; now: {planned})"
        )
    return changes
