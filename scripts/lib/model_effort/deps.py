"""The environment a driver reads: clock, randomness, git, terminal, price list and the processes it spawns.

Every field can be replaced, so a test drives a run without touching the real ones.
"""

from __future__ import annotations

import random
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from . import answer_key, check_jail, external, paths, rubric_judge, runner
from .execution import TrialRunner


def read_git_head_sha() -> str | None:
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


def stdin_is_tty() -> bool:
    return sys.stdin.isatty()


@dataclass(frozen=True)
class Deps:
    """Everything nondeterministic or environment-specific, so tests can inject it."""

    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    rng: random.Random = field(default_factory=random.Random)
    read_git_sha: Callable[[], str | None] = read_git_head_sha
    eval_paths: paths.EvalPaths = field(default_factory=paths.EvalPaths.default)
    pricing_table: dict = field(
        default_factory=lambda: external.pricing().load_pricing(paths.PRICING_PATH)
    )
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    stdin_is_tty: Callable[[], bool] = stdin_is_tty
    run_trial: TrialRunner = runner.run_trial
    run_judge_process: rubric_judge.ProcessRunner = runner.run_cli_process
    find_check_jail: Callable[[], check_jail.CheckJail | None] = (
        check_jail.find_working_jail
    )
    find_answer_key_paths: Callable[[], tuple[Path, ...]] = (
        answer_key.repo_answer_key_paths
    )
