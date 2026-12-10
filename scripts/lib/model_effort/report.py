"""Render what the operator sees while a run is going and after it ends: progress, stop notices, summary."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .arm_totals import ArmTotals
from .cost import total_cost_usd
from .formatting import escape_unprintable, format_usd
from .run_status import AbortReason
from .run_types import RunResult, TrialProgress
from .verdict import DECISION_KEEP, Verdict

NO_ERROR_TEXT = "no error text was recorded"
# An interrupt that reaches the CLI is outside the run's hold on the signals: before
# the first trial started, or after the run ended and reported what it saved.
INTERRUPTED_BEFORE_RUN_MESSAGE = (
    "error: interrupted before any trial started: nothing was run or spent"
)
INTERRUPTED_AFTER_RUN_MESSAGE = (
    "error: interrupted after the run ended: the messages above say what was saved"
)


def render_progress(progress: TrialProgress) -> str:
    """One line per completed trial: arm, fixture, trial number, outcome and cost."""
    result = progress.result
    cost_text = (
        format_usd(result.reported_cost_usd)
        if result.cost_reported
        else "cost not reported"
    )
    return (
        f"[{progress.arm_label}] fixture {progress.fixture_number}/{progress.fixture_count} "
        f"{progress.fixture_stem} trial {progress.trial_number}/{progress.trials_per_fixture}: "
        f"{result.outcome.value} {cost_text}"
    )


def render_stop_notice(run: RunResult) -> str:
    """Name why the run ended early and what the operator can do about it.

    Raises:
        ValueError: the run was not aborted.
    """
    if run.is_complete:
        raise ValueError("run was not aborted, so there is no stop to report")
    reason = run.abort_reason
    if reason is AbortReason.MAX_COST:
        return (
            f"error: run stopped early ({reason.value}): charged cost passed "
            "--max-cost; raise --max-cost to run the rest"
        )
    if reason is AbortReason.SPEND_CEILING:
        return (
            f"error: run stopped early ({reason.value}): the next trial could pass "
            "the approved amount plus its margin, so it was not dispatched. Raise "
            "approved_usd in the approval record and commit it, then --resume the artifact"
        )
    if reason is AbortReason.INFRA_FAILURE and run.stopping_trial is not None:
        trial = run.stopping_trial
        cause = escape_unprintable(trial.result.error or NO_ERROR_TEXT)
        return (
            f"error: run stopped early ({reason.value}): the {trial.arm_label} arm ended in "
            f"{trial.result.outcome.value}. Likely cause: {cause}. "
            "Fix that and rerun"
        )
    if reason is AbortReason.INTERRUPT:
        in_flight = (
            "the trial in flight was dropped"
            if run.started_trials > run.completed_trials
            else "no trial was in flight"
        )
        return (
            f"error: run stopped early ({reason.value}): {in_flight}; "
            f"{run.completed_trials} completed trials were kept"
        )
    if reason is AbortReason.HARNESS_ERROR:
        return (
            f"error: run stopped early ({reason.value}): "
            f"{escape_unprintable(run.harness_error or '')}. "
            f"{run.completed_trials} completed trials were kept; fix that and rerun"
        )
    raise ValueError(f"run stopped for a reason with no notice: {reason!r}")


def render_no_trials_notice() -> str:
    return (
        "error: interrupted before any trial started, so no artifact was written: "
        "rerun to start over"
    )


def render_unhandled_interrupt(*, run_started: bool) -> str:
    """The notice for an interrupt the run's hold on the signals did not absorb."""
    return (
        INTERRUPTED_AFTER_RUN_MESSAGE if run_started else INTERRUPTED_BEFORE_RUN_MESSAGE
    )


def render_interrupted_while_finishing(artifact_path: Path) -> str:
    """The notice for a signal that arrived while a complete run was being saved."""
    return (
        "error: interrupted while finishing the run: the artifact was written "
        f"to {artifact_path}"
    )


def render_summary(arms: Sequence[ArmTotals]) -> list[str]:
    """Per-arm outcome totals, then actual against estimated cost per arm and in total.

    When a rubric judge ran or was estimated, each cost names the judge's part
    (`cost X + judge Y`), and the estimate the judge's share, so the total
    matches the echoed estimate and the artifact.
    """
    lines = ["Summary:"]
    for arm in arms:
        counts = ", ".join(
            f"{outcome.value} {count}" for outcome, count in arm.outcome_counts.items()
        )
        lines.append(f"  {arm.label}: {counts}; {_render_cost(_CostFigures.of([arm]))}")
    lines.append(f"  total: {_render_cost(_CostFigures.of(arms))}")
    return lines


@dataclass(frozen=True)
class _CostFigures:
    actual_usd: float
    judge_usd: float
    unreported_estimate_usd: float
    estimated_usd: float
    estimated_judge_usd: float

    @classmethod
    def of(cls, arms: Sequence[ArmTotals]) -> _CostFigures:
        return cls(
            actual_usd=total_cost_usd(arm.actual_cost_usd for arm in arms),
            judge_usd=total_cost_usd(arm.judge_cost_usd for arm in arms),
            unreported_estimate_usd=total_cost_usd(
                arm.unreported_trials_estimate_usd for arm in arms
            ),
            estimated_usd=total_cost_usd(arm.estimated_cost_usd for arm in arms),
            estimated_judge_usd=total_cost_usd(
                arm.estimated_judge_cost_usd for arm in arms
            ),
        )


def _render_cost(figures: _CostFigures) -> str:
    """Show the actual cost; flag it as a lower bound when trials reported no cost."""
    lower_bound = (
        f" (lower bound; {format_usd(figures.unreported_estimate_usd)} charged as estimate "
        "for trials and judgements with no reported cost)"
        if figures.unreported_estimate_usd > 0
        else ""
    )
    has_judge = figures.judge_usd > 0 or figures.estimated_judge_usd > 0
    actual = format_usd(figures.actual_usd) + (
        f" + judge {format_usd(figures.judge_usd)}" if has_judge else ""
    )
    estimated = format_usd(figures.estimated_usd) + (
        f" + judge {format_usd(figures.estimated_judge_usd)}" if has_judge else ""
    )
    return f"cost {actual}{lower_bound}, estimated {estimated}"


def render_verdict(verdict: Verdict) -> str:
    """One line: the stress verdict, the tier it moves to, and why."""
    if verdict.decision == DECISION_KEEP:
        return f"Verdict: keep: {verdict.reason}"
    return (
        f"Verdict: {verdict.decision} to {verdict.model}/{verdict.effort} "
        f"({verdict.arm_label} arm): {verdict.reason}"
    )
