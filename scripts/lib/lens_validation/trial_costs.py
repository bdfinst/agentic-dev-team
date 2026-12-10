"""What a trial of each arm cost in finished lens runs, kept in a committed file that prices the next ones.

`scripts/lens_trial_costs.py` writes the file from run artifacts and names them in
it. An estimate reads the file, not the runs directory: a run that finishes while a
sweep is under way must not change the price, and so the hash, of an estimate a
human has approved.

An arm with no measured trial takes the highest per-trial cost measured on its
model. That overstates most lenses, which is the safe side for a spend approval.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from model_effort.arm import Arm
from model_effort.artifact_read import read_artifact
from model_effort.errors import UsageError
from model_effort.paths import REPO_ROOT, relative_to_repo

from .labels import BASELINE_AGENT
from .lens_run import load_lens_run

TRIAL_COSTS_PATH = REPO_ROOT / "evals" / "lens-validation" / "trial-costs.json"
TRIAL_COSTS_SCHEMA_VERSION = 1
# Dollars are rounded here so the same artifacts give the same file on every platform.
USD_DECIMALS = 6


@dataclass(frozen=True)
class MeasuredArm:
    """The mean cost of `trials` finished trials of one arm, all on `model`."""

    model: str
    trials: int
    per_trial_usd: float


@dataclass(frozen=True)
class TrialCosts:
    """Measured cost per trial by arm label; empty when nothing has been measured."""

    arms: Mapping[str, MeasuredArm] = field(default_factory=dict)

    def of_arm(self, arm: Arm) -> float | None:
        """The arm's own measured cost, or `None` when it has none on its current model."""
        measured = self.arms.get(arm.label)
        if measured is None or measured.model != arm.model:
            return None
        return measured.per_trial_usd

    def highest_on_model(self, model: str) -> float | None:
        """The dearest arm measured on `model`, or `None` when no arm ran on it."""
        return max(
            (arm.per_trial_usd for arm in self.arms.values() if arm.model == model),
            default=None,
        )


def measure(paths: Sequence[Path]) -> TrialCosts:
    """Each arm's mean cost over its finished trials in the artifacts at `paths`.

    A harness error, a replaced trial and a trial that reported no cost do not say
    what a trial costs, so they are left out. correctness-review's own arm is a view
    of B-correctness's trials and is left out too.

    Raises:
        UsageError: an artifact cannot be read or is incomplete, one run is listed
            twice, an arm's trials cost nothing, or an arm ran on two models,
            whose costs have no common mean.
    """
    read: set[str] = set()
    models: dict[str, str] = {}
    costs: dict[str, list[float]] = {}
    for path in paths:
        load_lens_run(path)  # refuses an unreadable or incomplete run, naming the file
        run = read_artifact(json.loads(path.read_text(encoding="utf-8")))
        if run.run_id in read:
            raise UsageError(f"{path}: run {run.run_id} is listed twice")
        read.add(run.run_id)
        for arm in run.arms:
            if models.setdefault(arm.label, arm.model) != arm.model:
                raise UsageError(
                    f"{path}: {arm.label} ran on {arm.model}, but on "
                    f"{models[arm.label]} in an earlier artifact; leave one out"
                )
        for trial in run.trials:
            if trial.finished and trial.cost_reported and trial.arm != BASELINE_AGENT:
                costs.setdefault(trial.arm, []).append(trial.cost_usd)
    means = {
        label: round(sum(spent) / len(spent), USD_DECIMALS)
        for label, spent in sorted(costs.items())
    }
    if free := [label for label, mean in means.items() if mean <= 0]:
        raise UsageError(f"the trials of {', '.join(free)} report a cost of $0")
    return TrialCosts(
        {
            label: MeasuredArm(models[label], len(costs[label]), mean)
            for label, mean in means.items()
        }
    )


def render_trial_costs(costs: TrialCosts, paths: Sequence[Path]) -> str:
    """The file's text: the costs and the artifacts they were measured from."""
    document = {
        "schema_version": TRIAL_COSTS_SCHEMA_VERSION,
        "runs": [str(relative_to_repo(path)) for path in paths],
        "arms": {
            label: {
                "model": arm.model,
                "trials": arm.trials,
                "per_trial_usd": arm.per_trial_usd,
            }
            for label, arm in costs.arms.items()
        },
    }
    return json.dumps(document, indent=2) + "\n"


def read_trial_costs(path: Path) -> TrialCosts:
    """The costs in the file at `path`; a missing file means nothing has been measured.

    Raises:
        UsageError: the file exists but is not a trial-costs file of this schema.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        version = document["schema_version"]
        if version != TRIAL_COSTS_SCHEMA_VERSION:
            raise ValueError(f"schema version {version!r}")
        return TrialCosts(
            {label: _measured_arm(entry) for label, entry in document["arms"].items()}
        )
    except FileNotFoundError:
        return TrialCosts()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        raise UsageError(
            f"cannot read trial costs {path} ({type(error).__name__}: {error}); "
            "write it again with scripts/lens_trial_costs.py"
        ) from error


def _measured_arm(entry: Mapping) -> MeasuredArm:
    model, trials = entry["model"], entry["trials"]
    if not isinstance(model, str) or not model:
        raise ValueError(f"model must be a name, got {model!r}")
    if isinstance(trials, bool) or not isinstance(trials, int) or trials < 1:
        raise ValueError(f"trials must be a positive integer, got {trials!r}")
    per_trial = entry["per_trial_usd"]
    if (
        isinstance(per_trial, bool)
        or not isinstance(per_trial, (int, float))
        or not 0 < per_trial < float("inf")
    ):
        raise ValueError(f"per_trial_usd must be a positive number, got {per_trial!r}")
    return MeasuredArm(model, trials, float(per_trial))
