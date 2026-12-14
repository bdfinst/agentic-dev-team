"""What a lens run prints to stderr: the estimate summary and a progress line after each trial."""

from __future__ import annotations

from pathlib import Path

from model_effort.formatting import format_usd
from model_effort.paths import relative_to_repo
from model_effort.run_types import TrialProgress

from .estimate import MODELLED, SAME_MODEL, SweepEstimate


def render_progress(progress: TrialProgress) -> str:
    """`<arm> <case> n/N spent $x of $est`: trial n of N on the case, and the run's spend so far.

    The spend and the estimate cover the whole run, an earlier session's included.
    """
    return (
        f"{progress.arm_label} {progress.fixture_stem} "
        f"{progress.trial_number}/{progress.trials_per_fixture} "
        f"spent {format_usd(progress.cumulative_charged_usd)} of {format_usd(progress.estimated_total_usd)}"
    )


def render_estimate(
    sweep: SweepEstimate, written_to: Path, approvals_dir: Path
) -> list[str]:
    """One line per arm, then each lens's total, the grand total and where the approval record goes."""
    lines = []
    for lens in sweep.lenses:
        for arm in lens.arms:
            lines.append(
                f"{lens.lens} {arm.label}: {arm.trials} trials x "
                f"{format_usd(arm.per_trial_usd)} ({arm.source}) = "
                f"{format_usd(arm.total_usd)}"
            )
        lines.append(f"{lens.lens} total: {format_usd(lens.total_usd)}")
    sources = {arm.source for lens in sweep.lenses for arm in lens.arms}
    if SAME_MODEL in sources:
        lines.append(
            f"{SAME_MODEL}: the arm has not run yet; the highest cost measured on its model"
        )
    if MODELLED in sources:
        lines.append(
            f"{MODELLED}: the size model's estimate; nothing has been measured on the model"
        )
    lines.append(f"estimated total: {format_usd(sweep.grand_total_usd)}")
    lines.append(f"estimate hash: {sweep.hash}")
    lines.append(f"estimate written: {relative_to_repo(written_to)}")
    lines.append(
        "to approve: post the estimate on the issue, then commit the approval "
        f"record {relative_to_repo(approvals_dir / f'{sweep.hash}.json')}"
    )
    return lines
