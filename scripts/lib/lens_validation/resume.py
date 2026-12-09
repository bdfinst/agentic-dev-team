"""Pick up an interrupted lens run from its artifact.

The artifact says which trials are done. A trial that matched or missed is done;
one that ended in a harness error, or never ran, is run again. Resuming finishes
the same artifact in place, so the checks here refuse a run that is no longer the
one the artifact describes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from model_effort.artifact import read_artifact
from model_effort.errors import UsageError
from model_effort.execution import TrialKey
from model_effort.outcome import TrialKind

from .lens_artifact import META_KEY, SAME_AS_KEY
from .planning import LensPlan

_FINISHED = frozenset({TrialKind.MATCH, TrialKind.MISS})


@dataclass(frozen=True)
class Previous:
    """A run's artifact, read for resuming.

    `data` is the artifact without the same-arm view, which is rebuilt on save.
    `spent_usd` is what the trials in it were charged.
    """

    path: Path
    data: dict
    run_id: str
    trials_per_case: int
    cases: tuple[str, ...]
    completed: frozenset[TrialKey]
    spent_usd: float


def load_previous(path: Path, lens: str) -> Previous:
    """Read the lens-validation artifact at `path`.

    Raises:
        UsageError: the file is not a readable lens-validation artifact of this
            schema, or it is one for another lens.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        meta = data[META_KEY]
        own_arms = [arm for arm in data["arms"] if SAME_AS_KEY not in arm]
        run = read_artifact({**data, "arms": own_arms})
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UsageError(
            f"cannot resume {path}: it is not a readable lens-validation artifact "
            f"({type(error).__name__}: {error})"
        ) from error
    if meta["lens"] != lens:
        raise UsageError(
            f"cannot resume {path}: it validates lens {meta['lens']!r}, not {lens!r}"
        )
    return Previous(
        path=path,
        data={**data, "arms": own_arms},
        run_id=run.run_id,
        trials_per_case=meta["trials_per_case"],
        cases=tuple(meta["cases"]),
        completed=frozenset(
            (trial.arm, trial.case_id, trial.trial_index)
            for trial in run.trials
            if trial.kind in _FINISHED and not trial.superseded
        ),
        spent_usd=sum(
            arm["totals"]["actual_cost_usd"]
            + arm["totals"]["unreported_trials_estimate_usd"]
            for arm in own_arms
        ),
    )


def refuse_changed_run(previous: Previous, run: LensPlan) -> None:
    """Refuse a plan that is not the run `previous` describes, or that has nothing left to run.

    Raises:
        UsageError: the cases, or an arm's model, effort or prompt source,
            differ from the artifact's, or every planned trial is finished.
    """
    changes = []
    if run.cases.stems != previous.cases:
        changes.append(
            f"the cases changed (artifact: {', '.join(previous.cases)}; "
            f"now: {', '.join(run.cases.stems)})"
        )
    recorded = {
        arm["label"]: (arm["model"], arm["effort"], arm["prompt_source"])
        for arm in previous.data["arms"]
    }
    planned = {
        arm.label: (arm.model, arm.effort, arm.require_prompt().source)
        for arm in run.plan.arms
    }
    if planned != recorded:
        changes.append(
            f"an arm's model, effort or prompt source changed (artifact: {recorded}; "
            f"now: {planned})"
        )
    if changes:
        raise UsageError(
            f"cannot resume {previous.path}: {'; '.join(changes)}. Restore them, or "
            "start a new run"
        )
    if not run.planned_keys() - previous.completed:
        raise UsageError(
            f"nothing to resume: every trial in {previous.path} matched or missed"
        )
