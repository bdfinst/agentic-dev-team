"""What a run adds to the plain run: an earlier session to finish, wording, shaping, checkpoints and a spend ceiling.

One frozen object carries them from the command to the session and on to the
trial loop, so a caller sets only the extras it uses and a new one is a new field,
not a new parameter on every function between.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from .outcome import Outcome
from .run_types import TrialKey, TrialProgress
from .stop_rules import SpendCeiling

# Takes the built artifact dict and returns the one to write.
ShapeArtifact = Callable[[dict], dict]
RenderProgress = Callable[[TrialProgress], str]


@dataclass(frozen=True)
class PriorRun:
    """What an earlier session of the same run already did, for a run that finishes it.

    `completed` trials are not run again. `charged_usd` is what the earlier
    session was charged, counted toward the spend limit so `--max-cost` bounds
    the whole run. `outcomes_by_arm` seeds each arm's outcome history, so the
    stop rule for an arm that never got a first answer judges the arm by its
    whole run, not by the first trial this session happens to rerun.
    """

    completed: frozenset[TrialKey] = frozenset()
    charged_usd: float = 0.0
    outcomes_by_arm: Mapping[str, Sequence[Outcome]] = field(default_factory=dict)


# A run with no earlier session.
NO_PRIOR_RUN = PriorRun()


@dataclass(frozen=True)
class RunOptions:
    """The extras of a run; the defaults are a plain run.

    `prior` is what an earlier session of the same run did: its trials are not run
    again and its spend counts toward the spend limit. `render_progress` words each
    progress line (the harness's own wording when `None`), and `shape_artifact`
    rewrites the built artifact before it is saved. With `checkpoint`, the artifact
    is rewritten (as an interrupted run's) after every recorded trial, so a killed
    process keeps each paid trial. With `per_trial_usd_by_arm`, the run is priced at
    those per-trial costs, not the size model's, in the echo, the spend limit and
    the progress line. With `ceiling_usd`, a trial that could pass it, by its arm's
    per-trial cost, is not dispatched.

    Raises:
        ValueError: `ceiling_usd` is set without `per_trial_usd_by_arm`.
    """

    prior: PriorRun = NO_PRIOR_RUN
    render_progress: RenderProgress | None = None
    shape_artifact: ShapeArtifact | None = None
    checkpoint: bool = False
    ceiling_usd: float | None = None
    per_trial_usd_by_arm: Mapping[str, float] | None = None

    def __post_init__(self) -> None:
        if self.ceiling_usd is not None and self.per_trial_usd_by_arm is None:
            raise ValueError("a spend ceiling needs the per-trial cost of each arm")

    @property
    def ceiling(self) -> SpendCeiling | None:
        """The ceiling the per-trial costs are checked against, or `None` without one."""
        if self.ceiling_usd is None or self.per_trial_usd_by_arm is None:
            return None
        return SpendCeiling(self.ceiling_usd, self.per_trial_usd_by_arm)


# A plain run.
PLAIN_RUN = RunOptions()
