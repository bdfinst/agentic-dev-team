#!/usr/bin/env python3
"""Compare an agent's frontmatter model/effort (baseline) with a candidate.

Runs each trial through `claude -p` with the agent's read-only built-in tools
(plus its write tools under Claude Code's Bash sandbox, for an agent
evals/model-effort/graders.json marks `sandbox: true`) against a fresh copy of a
fixture, grades it with the agent's grader from that map, and
writes one JSON artifact per run to the runs directory. The fixtures, their
expected entries and the knowledge directory are copied once when the run is
planned, so editing them mid-run changes nothing. Trials alternate
baseline, candidate, baseline, ... so a broken candidate fails on its first trial.

With --stress the arms are the frontmatter tier, one step down and one step up,
and the artifact records a downgrade/upgrade/keep verdict. --batch <tier> runs
--stress for every agent at that frontmatter model tier, after one combined
estimate (rubric judge included) and one approval; it stops at the first run
that does not complete.

Ctrl-C, SIGTERM and SIGHUP are held from the first trial until the artifact is saved:
one that arrives while a trial runs kills that trial and ends the run, keeping the
completed trials; one that arrives later starts no further trial and keeps every
completed one; the artifact is saved before the run exits. A SIGHUP the process
ignores (`nohup`) never stops the run.

Exit codes:
  0  the run completed and the artifact was written
  1  the run was declined, stopped early (spend limit, systemic failure, Ctrl-C or
     a termination signal, or an unexpected error; the artifact keeps the
     completed trials), a signal arrived while the finished run was being saved
     (the artifact is still written), or the artifact could not be written (its
     JSON is printed to stdout so paid results survive)
  2  usage error or pre-run refusal
Messages go to stderr.
"""

from __future__ import annotations

import argparse
import random
import subprocess
import sys
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

# The only sys.path bootstrap: it makes the `model_effort` package importable.
_PACKAGE_PARENT = Path(__file__).resolve().parent / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from model_effort import (
    answer_key,
    batch,
    check_jail,
    external,
    interrupts,
    paths,
    rubric_judge,
    runner,
    session,
)
from model_effort.cli_args import add_run_args, positive_int
from model_effort.errors import UsageError
from model_effort.execution import TrialRunner
from model_effort.judge_tier import MODEL_TIERS
from model_effort.plan import RunPlan, plan_run
from model_effort.run_types import TrialSettings
from model_effort.stop_rules import SpendLimit
from model_effort.stress_arms import Axis
from model_effort.trial_count import (
    DEFAULT_TRIALS,
    HIGH_STAKES_AGENTS,
    HIGH_STAKES_TRIALS,
    RUBRIC_TRIALS,
    resolve_trials,
)


def _read_git_head_sha() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=paths.REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return completed.stdout.strip() or None


def _stdin_is_tty() -> bool:
    return sys.stdin.isatty()


@dataclass(frozen=True)
class Deps:
    """Everything nondeterministic or environment-specific, so tests can inject it."""

    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    rng: random.Random = field(default_factory=random.Random)
    read_git_sha: Callable[[], str | None] = _read_git_head_sha
    eval_paths: paths.EvalPaths = field(default_factory=paths.EvalPaths.default)
    pricing_table: dict = field(
        default_factory=lambda: external.pricing().load_pricing(paths.PRICING_PATH)
    )
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    stdin_is_tty: Callable[[], bool] = _stdin_is_tty
    run_trial: TrialRunner = runner.run_trial
    run_judge_process: rubric_judge.ProcessRunner = runner.run_cli_process
    find_check_jail: Callable[[], check_jail.CheckJail | None] = (
        check_jail.find_working_jail
    )
    find_answer_key_paths: Callable[[], tuple[Path, ...]] = (
        answer_key.repo_answer_key_paths
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="model_effort_ab.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "agent",
        nargs="?",
        help="agent name, as in plugins/dev-team/agents/<agent>.md (omit with --batch)",
    )
    parser.add_argument(
        "--batch",
        choices=MODEL_TIERS,
        help="stress batch: a --stress run for every agent whose frontmatter model is "
        "this tier, with one combined estimate (rubric judge included) and one "
        "approval; agents that cannot run are listed as skipped",
    )
    parser.add_argument(
        "--model",
        help="candidate model alias (default: the agent's frontmatter `model:`; "
        "the candidate must differ from the frontmatter in --model or --effort)",
    )
    parser.add_argument(
        "--effort",
        help="candidate effort level (default: the agent's frontmatter `effort:`)",
    )
    parser.add_argument(
        "--stress",
        action="store_true",
        help="stress-matrix run: the frontmatter tier, one step down and one step up "
        "(see --axis), with a downgrade/upgrade/keep verdict in the artifact; "
        "cannot be combined with --model or --effort",
    )
    parser.add_argument(
        "--axis",
        type=Axis,
        choices=list(Axis),
        default=Axis.MODEL,
        help="ladder a --stress step moves on first: model (haiku, sonnet, opus) or "
        "effort (low ... max); a step with no rung left there moves on the other "
        "ladder (default: model)",
    )
    parser.add_argument(
        "--fixtures",
        dest="fixture_stems",
        help="comma-separated fixture stems (default: every evals/expected/*.json "
        "entry that names the agent)",
    )
    parser.add_argument(
        "--trials",
        type=positive_int,
        help=f"trials per arm per fixture (default: {HIGH_STAKES_TRIALS} for "
        f"{', '.join(sorted(HIGH_STAKES_AGENTS))}; {RUBRIC_TRIALS} for rubric-judged "
        f"agents; otherwise {DEFAULT_TRIALS}). The grader per agent comes from "
        "evals/model-effort/graders.json",
    )
    parser.add_argument(
        "--allow-unjailed-checks",
        action="store_true",
        help="run a fixture's test commands (agent-written code) without a jail when "
        "no working sandbox-exec (macOS) or bwrap (Linux) is found; use only on a "
        "disposable machine",
    )
    add_run_args(parser, paths.RUNS_DIR)
    return parser


def _split_csv(text: str | None) -> list[str] | None:
    if text is None:
        return None
    return list(dict.fromkeys(part.strip() for part in text.split(",") if part.strip()))


def main(argv: Sequence[str] | None = None, *, deps: Deps | None = None) -> int:
    deps = deps or Deps()
    args = _build_parser().parse_args(argv)
    return session.run_cli(lambda guard: _run(args, deps, guard))


def _settings_for(args: argparse.Namespace, plan: RunPlan) -> TrialSettings:
    return TrialSettings(
        trials=resolve_trials(args.trials, plan.agent, plan.grading.kind),
        trial_timeout_seconds=args.trial_timeout_seconds,
        claude_bin=args.claude_bin,
    )


def _check_target(args: argparse.Namespace) -> None:
    if args.batch is None and args.agent is None:
        raise UsageError("name an agent, or pass --batch haiku|sonnet|opus")
    if args.batch is None:
        return
    if args.agent is not None:
        raise UsageError("--batch runs every agent at its tier: drop the agent name")
    if args.model or args.effort or args.fixture_stems:
        raise UsageError(
            "--batch picks each agent's arms and fixtures: drop --model, --effort "
            "and --fixtures"
        )


def _run(args: argparse.Namespace, deps: Deps, guard: interrupts.RunGuard) -> int:
    _check_target(args)
    console = session.Console(deps.stdin, deps.stdin_is_tty, sys.stdout, sys.stderr)
    spend_limit = (
        SpendLimit(args.max_cost_usd) if args.max_cost_usd is not None else None
    )
    if args.batch is not None:
        return _run_batch(args, deps, guard, console, spend_limit)
    with _plan_from(args, deps) as plan:
        settings = _settings_for(args, plan)
        return session.run_session(
            plan,
            settings,
            spend_limit,
            console,
            assume_yes=args.yes,
            pricing_table=deps.pricing_table,
            run_trial=deps.run_trial,
            run_judge_process=deps.run_judge_process,
            guard=guard,
        )


def _run_batch(
    args: argparse.Namespace,
    deps: Deps,
    guard: interrupts.RunGuard,
    console: session.Console,
    spend_limit: SpendLimit | None,
) -> int:
    stress_args = argparse.Namespace(**{**vars(args), "stress": True})

    def plan_agent(agent: str) -> AbstractContextManager[RunPlan]:
        return _plan_from(stress_args, deps, agent)

    with batch.plan_batch(
        args.batch, deps.eval_paths.agents_dir, plan_agent
    ) as planned:
        return batch.run_batch(
            planned,
            lambda plan: _settings_for(args, plan),
            spend_limit,
            console,
            assume_yes=args.yes,
            pricing_table=deps.pricing_table,
            run_trial=deps.run_trial,
            run_judge_process=deps.run_judge_process,
            guard=guard,
        )


def _plan_from(
    args: argparse.Namespace, deps: Deps, agent: str | None = None
) -> AbstractContextManager[RunPlan]:
    return plan_run(
        agent or args.agent,
        candidate_model=args.model,
        candidate_effort=args.effort,
        fixture_stems=_split_csv(args.fixture_stems),
        runs_dir=args.runs_dir,
        now=deps.clock(),
        rng=deps.rng,
        git_sha=deps.read_git_sha(),
        eval_paths=deps.eval_paths,
        allow_unjailed_checks=args.allow_unjailed_checks,
        find_check_jail=deps.find_check_jail,
        find_answer_key_paths=deps.find_answer_key_paths,
        stress_axis=args.axis if args.stress else None,
        pricing_table=deps.pricing_table,
    )


if __name__ == "__main__":
    sys.exit(main())
