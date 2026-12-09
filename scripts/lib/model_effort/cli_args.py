"""The command-line options every harness driver shares: how a run is timed, capped, approved, invoked and stored."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from . import invocation, paths, runner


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
