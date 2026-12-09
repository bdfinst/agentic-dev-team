"""One run from the operator's side: price it, ask approval, run the trials, write the artifact.

All text goes through the injected `Console`, so the flow can be driven without
touching the process's real streams.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TextIO

from . import (
    approval,
    arm_totals,
    artifact,
    artifact_store,
    config_echo,
    estimate,
    interrupts,
    report,
    verdict,
)
from .errors import UsageError
from .execution import NO_PRIOR_RUN, PriorRun, TrialRunner, run_trials
from .formatting import format_usd
from .plan import RunPlan
from .rubric_judge import ProcessRunner
from .run_status import AbortReason
from .run_types import RunResult, TrialProgress, TrialSettings
from .stop_rules import SpendCeiling, SpendLimit

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

# Takes the built artifact dict and returns the one to write.
ShapeArtifact = Callable[[dict], dict]
RenderProgress = Callable[[TrialProgress], str]


@dataclass(frozen=True)
class Console:
    """The operator's terminal: where approval is read from and messages are written."""

    stdin: TextIO
    stdin_is_tty: Callable[[], bool]
    stdout: TextIO
    stderr: TextIO


def run_session(
    plan: RunPlan,
    settings: TrialSettings,
    spend_limit: SpendLimit | None,
    console: Console,
    *,
    assume_yes: bool,
    pricing_table: dict,
    run_trial: TrialRunner,
    guard: interrupts.RunGuard,
    run_judge_process: ProcessRunner | None = None,
    prior: PriorRun = NO_PRIOR_RUN,
    render_progress: RenderProgress = report.render_progress,
    shape_artifact: ShapeArtifact | None = None,
    checkpoint: bool = False,
    ceiling: SpendCeiling | None = None,
    per_trial_usd_by_arm: Mapping[str, float] | None = None,
) -> int:
    """Run the plan from estimate to artifact and return the exit code.

    `prior` is what an earlier session of the same run did: its trials are not
    run again and its spend counts toward `spend_limit`. `render_progress` words
    each progress line, and `shape_artifact` rewrites the built artifact before
    it is saved. With `checkpoint`, the artifact is rewritten (as an interrupted
    run's) after every recorded trial, so a killed process keeps each paid trial;
    a checkpoint that cannot be written is skipped, and the final save reports.
    With `ceiling`, a trial that could pass it is not dispatched (see `run_trials`).
    With `per_trial_usd_by_arm`, the run is priced at those per-trial costs, not the
    size model's, in the echo, the spend limit and the progress line.

    The interrupt signals are held through `guard` from just before the first
    trial until the artifact is saved and the summary printed; `guard.started` is
    true from then on. One that arrives while the finished run is being saved, or
    as the signals are released, turns a clean exit into `EXIT_FAILED` after the
    save. One that arrives before the signals are held, or after this returns, is
    the caller's to report.

    Raises:
        UsageError: a model is unpriced, or the estimate is above `spend_limit`.
    """
    run_estimate = estimate_and_echo(
        plan,
        settings,
        spend_limit,
        pricing_table,
        console,
        prior,
        per_trial_usd_by_arm,
    )
    refusal = approval.refusal_unless_approved(
        assume_yes=assume_yes,
        stdin=console.stdin,
        stdin_is_tty=console.stdin_is_tty,
        stderr=console.stderr,
    )
    if refusal is not None:
        print(f"error: {refusal}", file=console.stderr)
        return EXIT_FAILED

    def print_progress(progress: TrialProgress) -> None:
        print(render_progress(progress), file=console.stderr)

    exit_code = EXIT_FAILED
    with guard.held():
        run = run_trials(
            plan,
            settings,
            run_estimate,
            run_trial=run_trial,
            run_judge_process=run_judge_process,
            spend_limit=spend_limit,
            ceiling=ceiling,
            on_trial=print_progress,
            prior=prior,
            checkpoint=(
                partial(
                    write_checkpoint, plan, run_estimate, shape_artifact=shape_artifact
                )
                if checkpoint
                else None
            ),
        )
        exit_code = finish_run(
            plan, run, run_estimate, console, shape_artifact=shape_artifact
        )
    if guard.arrived and exit_code == EXIT_OK:
        print(
            report.render_interrupted_while_finishing(plan.artifact_path),
            file=console.stderr,
        )
        return EXIT_FAILED
    return exit_code


def estimate_and_echo(
    plan: RunPlan,
    settings: TrialSettings,
    spend_limit: SpendLimit | None,
    pricing_table: dict,
    console: Console,
    prior: PriorRun = NO_PRIOR_RUN,
    per_trial_usd_by_arm: Mapping[str, float] | None = None,
) -> estimate.RunEstimate:
    """Price the run, print the configuration and estimate, then enforce the spend limit.

    With `per_trial_usd_by_arm`, each arm costs that much per planned trial instead
    of the size model's estimate.

    The echo comes before the limit check so a refused run still shows the figures.
    A run that finishes an earlier session (`prior`) prices only the trials still
    to run, and the limit applies to that estimate plus what the session spent.

    Raises:
        UsageError: a model is unpriced, or the estimate is above `spend_limit`.
    """
    run_estimate = estimate.estimate_run(
        plan.arms,
        plan.fixtures,
        settings.trials.count,
        pricing_table,
        judge=plan.grading.judge,
        judge_sees_changes=plan.grading.sandbox,
        arm_fixtures=(
            {arm.label: plan.fixtures_for(arm) for arm in plan.arms}
            if plan.arm_stems is not None
            else None
        ),
        completed=prior.completed,
    )
    if per_trial_usd_by_arm is not None:
        run_estimate = run_estimate.priced_per_trial(per_trial_usd_by_arm)
    for line in config_echo.render_config(plan, settings, run_estimate):
        print(line, file=console.stderr)
    total_usd = run_estimate.estimated_total_usd + prior.charged_usd
    if spend_limit is not None and spend_limit.refuses(total_usd):
        already_spent = (
            f", with {format_usd(prior.charged_usd)} already spent,"
            if prior.charged_usd
            else ""
        )
        raise UsageError(
            f"estimated total {format_usd(total_usd)}{already_spent} is above "
            f"--max-cost {format_usd(spend_limit.max_cost_usd)}: raise --max-cost, "
            "or lower --trials or --fixtures"
        )
    return run_estimate


def finish_run(
    plan: RunPlan,
    run: RunResult,
    run_estimate: estimate.RunEstimate,
    console: Console,
    *,
    shape_artifact: ShapeArtifact | None = None,
) -> int:
    """Write the artifact for a run that started a trial, report, and pick the exit code.

    `shape_artifact` rewrites the built artifact dict before it is rendered.

    The caller holds the interrupt signals until this returns, so the artifact is
    built, rendered and saved once, and describes the run as it ended. It is saved
    before anything is printed, so a failing terminal cannot cost the paid results.
    """
    if run.started_trials == 0:
        # A ceiling that blocks the first trial is a stop with its own advice, not an interrupt.
        notice = (
            report.render_stop_notice(run)
            if run.abort_reason is AbortReason.SPEND_CEILING
            else report.render_no_trials_notice()
        )
        print(notice, file=console.stderr)
        return EXIT_FAILED
    stress_verdict = _stress_verdict(plan, run)
    data = _artifact_data(plan, run, run_estimate, stress_verdict, shape_artifact)
    save_exit_code = save_artifact(
        plan.artifact_path, artifact_store.render_artifact(data), console
    )
    if not run.is_complete:
        print(report.render_stop_notice(run), file=console.stderr)
    summary = report.render_summary(
        [
            arm_totals.compute_arm_totals(arm_run, run_estimate)
            for arm_run in run.arm_runs
        ]
    )
    for line in summary:
        print(line, file=console.stderr)
    if stress_verdict is not None:
        print(report.render_verdict(stress_verdict), file=console.stderr)
    if save_exit_code == EXIT_OK:
        print(f"artifact written: {plan.artifact_path}", file=console.stderr)
    return save_exit_code if run.is_complete else EXIT_FAILED


def _stress_verdict(plan: RunPlan, run: RunResult) -> verdict.Verdict | None:
    if not plan.stress:
        return None
    return verdict.stress_verdict(
        plan.agent,
        run.arm_runs,
        plan.grading,
        [fixture.stem for fixture in plan.fixtures],
        run.abort_reason,
    )


def _artifact_data(
    plan: RunPlan,
    run: RunResult,
    run_estimate: estimate.RunEstimate,
    stress_verdict: verdict.Verdict | None,
    shape_artifact: ShapeArtifact | None,
) -> dict:
    data = artifact.build_artifact(
        plan.metadata,
        run.arm_runs,
        run_estimate,
        plan.profile,
        run.abort_reason,
        plan.grading,
        fixture_stems=[fixture.stem for fixture in plan.fixtures],
        verdict=(
            verdict.verdict_dict(stress_verdict) if stress_verdict is not None else None
        ),
        planned_pairs=plan.planned_pairs() if plan.arm_stems is not None else None,
    )
    return shape_artifact(data) if shape_artifact is not None else data


def write_checkpoint(
    plan: RunPlan,
    run_estimate: estimate.RunEstimate,
    run: RunResult,
    *,
    shape_artifact: ShapeArtifact | None = None,
) -> None:
    """Replace the artifact with the trials recorded so far, as an interrupted run's.

    A write that fails is skipped: the run goes on, and the final save reports a
    failure that persists.
    """
    data = _artifact_data(
        plan, run, run_estimate, _stress_verdict(plan, run), shape_artifact
    )
    with suppress(OSError):
        artifact_store.write_artifact(
            plan.artifact_path, artifact_store.render_artifact(data)
        )


def save_artifact(path: Path, text: str, console: Console) -> int:
    """Write the artifact atomically; if the write fails, print the JSON.

    The trials are paid for, so their results must survive a failed write.
    """
    try:
        artifact_store.write_artifact(path, text)
    except OSError as error:
        console.stdout.write(text)
        print(
            f"error: cannot write artifact {path}: {error}. The trials ran; the artifact "
            f"JSON is on stdout. Save it to a new file in {path.parent}.",
            file=console.stderr,
        )
        return EXIT_FAILED
    return EXIT_OK


def run_cli(body: Callable[[interrupts.RunGuard], int]) -> int:
    """Run `body` as a command-line run: a pre-run refusal exits 2, an interrupt outside the run exits 1.

    SIGTERM and SIGHUP act like Ctrl-C until `body` holds the signals through its
    guard; an interrupt that still reaches here came before the run started or
    after it reported.
    """
    guard = interrupts.RunGuard()
    with interrupts.termination_as_interrupt():
        try:
            return body(guard)
        except UsageError as error:
            print(f"error: {error}", file=sys.stderr)
            return EXIT_USAGE
        except KeyboardInterrupt:
            print(
                report.render_unhandled_interrupt(run_started=guard.started),
                file=sys.stderr,
            )
            return EXIT_FAILED
