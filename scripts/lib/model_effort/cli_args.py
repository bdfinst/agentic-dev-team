"""The command-line options every harness driver shares: how a run is timed, capped, approved, invoked and stored."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from . import invocation, paths, runner
from .deps import Deps
from .run_types import TrialSettings
from .session import Console
from .stop_rules import SpendLimit
from .trial_count import TrialCount


def positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a positive integer: pass a whole number of 1 or more"
        )
    return value


def positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = 0.0
    if not 0 < value < math.inf:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive number")
    return value


def add_run_args(parser: argparse.ArgumentParser, runs_dir: Path) -> None:
    """Add `--trial-timeout`, `--max-cost`, `--yes`, `--claude-bin` and `--runs-dir`.

    `runs_dir` is where the driver writes artifacts by default.
    """
    parser.add_argument(
        "--trial-timeout",
        type=positive_int,
        dest="trial_timeout_seconds",
        default=runner.DEFAULT_TRIAL_TIMEOUT_SECONDS,
        help="seconds before a trial is killed and recorded as timeout "
        f"(default: {runner.DEFAULT_TRIAL_TIMEOUT_SECONDS})",
    )
    parser.add_argument(
        "--max-cost",
        type=positive_float,
        dest="max_cost_usd",
        help="dollars; refuse to run when the estimate (rubric judge included) is "
        "above this, and stop the run once the charged cost is above this: each "
        "trial's and each rubric judgement's reported cost, or its estimate when it "
        "reported none (no default)",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="start without the confirmation prompt (required when stdin is not a TTY)",
    )
    parser.add_argument(
        "--claude-bin",
        default=invocation.DEFAULT_CLAUDE_BIN,
        help=f"claude executable to run (default: {invocation.DEFAULT_CLAUDE_BIN})",
    )
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=runs_dir,
        help="directory the artifact is written to "
        f"(default: {paths.relative_to_repo(runs_dir)})",
    )


def console_from(deps: Deps) -> Console:
    """The operator's terminal: `deps`' stdin, and the process's stdout and stderr as they are now."""
    return Console(deps.stdin, deps.stdin_is_tty, sys.stdout, sys.stderr)


def spend_limit_from(max_cost_usd: float | None) -> SpendLimit | None:
    """The `--max-cost` limit, or `None` when the flag was not given."""
    return SpendLimit(max_cost_usd) if max_cost_usd is not None else None


def trial_settings_from(args: argparse.Namespace, trials: TrialCount) -> TrialSettings:
    """The trial settings `add_run_args` options give, for `trials` trials."""
    return TrialSettings(
        trials=trials,
        trial_timeout_seconds=args.trial_timeout_seconds,
        claude_bin=args.claude_bin,
    )
