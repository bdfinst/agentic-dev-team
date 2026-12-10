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
from typing import TYPE_CHECKING

from model_effort.artifact import prompt_sha256
from model_effort.artifact_read import read_artifact
from model_effort.errors import UsageError
from model_effort.outcome import Outcome
from model_effort.run_options import PriorRun
from model_effort.run_types import TrialKey

from .artifact_lock import artifact_lock
from .lens_artifact import SAME_AS_KEY, UNREADABLE_ERRORS, read_meta

if TYPE_CHECKING:
    from .planning import LensPlan


@dataclass(frozen=True)
class RecordedRun:
    """What a lens-validation artifact records of the run it came from."""

    lens: str
    trials_per_case: int
    case_ids: tuple[str, ...]
    own_case_ids: tuple[str, ...]
    grading_lenses: dict[str, str]
    # Arm label to (model, effort, prompt source).
    arms: dict[str, tuple[str, str, str]]
    # Arm label to the SHA-256 of its prompt text; an artifact that predates it has none.
    prompt_hashes: dict[str, str | None]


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
    except UsageError as error:
        raise UsageError(
            f"cannot resume {path}: it is not a readable lens-validation artifact "
            f"({error})"
        ) from error
    except UNREADABLE_ERRORS as error:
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
    meta = read_meta(data)
    own_arms = [arm for arm in data["arms"] if SAME_AS_KEY not in arm]
    run = read_artifact({**data, "arms": own_arms})
    recorded = RecordedRun(
        lens=meta.lens,
        trials_per_case=meta.trials_per_case,
        case_ids=meta.case_ids,
        own_case_ids=meta.own_case_ids,
        grading_lenses=dict(meta.grading_lenses),
        arms={
            arm.label: (arm.model, arm.effort, arm.prompt_source) for arm in run.arms
        },
        prompt_hashes={arm.label: arm.prompt_sha256 for arm in run.arms},
    )
    return Previous(
        path=path,
        run_id=run.run_id,
        recorded=recorded,
        data={**data, "arms": own_arms},
        completed=frozenset(
            (trial.arm, trial.case_id, trial.trial_index)
            for trial in run.trials
            if trial.finished
        ),
        outcomes_by_arm={arm.label: arm.finished_outcomes for arm in run.arms},
        spent_usd=sum(arm.charged_usd for arm in run.arms),
    )


def refuse_unresumable_run(previous: Previous, lens_plan: LensPlan) -> None:
    """Refuse a plan that is not the run `previous` describes, or that has nothing left to run.

    A placeholder describes nothing, so any plan fits it.

    Raises:
        UsageError: the cases, the lens's own cases, a case's grading lens, or an
            arm's model, effort or prompt source differ from the artifact's, or
            every planned trial is finished.
    """
    recorded = previous.recorded
    if recorded is not None:
        changes = _changes(recorded, lens_plan)
        if changes:
            raise UsageError(
                f"cannot resume {previous.path}: {'; '.join(changes)}. Restore them, "
                "or start a new run"
            )
    if not lens_plan.planned_keys() - previous.completed:
        raise UsageError(
            f"nothing to resume: every trial in {previous.path} matched or missed"
        )


def _changes(recorded: RecordedRun, lens_plan: LensPlan) -> list[str]:
    changes = []
    if lens_plan.cases.case_ids != recorded.case_ids:
        changes.append(
            f"the cases changed (artifact: {', '.join(recorded.case_ids)}; "
            f"now: {', '.join(lens_plan.cases.case_ids)})"
        )
    own_case_ids = tuple(sorted(lens_plan.cases.own_case_ids))
    if own_case_ids != recorded.own_case_ids:
        changes.append(
            f"the lens's own cases changed (artifact: {', '.join(recorded.own_case_ids)}; "
            f"now: {', '.join(own_case_ids)})"
        )
    grading_lenses = {
        case.case_id: case.grading_lens for case in lens_plan.cases.entries
    }
    regraded = sorted(
        case_id
        for case_id in grading_lenses.keys() & recorded.grading_lenses.keys()
        if grading_lenses[case_id] != recorded.grading_lenses[case_id]
    )
    if regraded:
        changes.append(f"the lens that grades a case changed ({', '.join(regraded)})")
    planned = {
        arm.label: (arm.model, arm.effort, arm.require_prompt().source)
        for arm in lens_plan.plan.arms
    }
    if planned != recorded.arms:
        changes.append(
            "an arm's model, effort or prompt source changed "
            f"(artifact: {recorded.arms}; now: {planned})"
        )
    rewritten = sorted(
        arm.label
        for arm in lens_plan.plan.arms
        if recorded.prompt_hashes.get(arm.label) is not None
        and recorded.prompt_hashes[arm.label]
        != prompt_sha256(arm.require_prompt().text)
    )
    if rewritten:
        changes.append(f"an arm's prompt text changed ({', '.join(rewritten)})")
    return changes
