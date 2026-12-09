"""The progress line a lens run prints to stderr after each trial."""

from __future__ import annotations

from model_effort.formatting import format_usd
from model_effort.run_types import TrialProgress


def render_progress(progress: TrialProgress, *, prior_spend_usd: float = 0.0) -> str:
    """`<arm> <case> n/N spent $x of $est`: trial n of N on the case, and the run's spend so far.

    `prior_spend_usd` is what the run being resumed already charged.
    """
    spent = prior_spend_usd + progress.cumulative_charged_usd
    return (
        f"{progress.arm_label} {progress.fixture_stem} "
        f"{progress.trial_number}/{progress.trials_per_fixture} "
        f"spent {format_usd(spent)} of {format_usd(progress.estimated_total_usd)}"
    )
