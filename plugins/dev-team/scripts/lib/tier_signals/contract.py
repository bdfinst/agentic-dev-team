"""plugins/dev-team/scripts/lib/tier_signals/contract.py — signal contract.

A signal module exposes `SIGNALS`, a list of functions `(ctx: Ctx) -> Result | None`.
A signal returns None when it does not fire.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tier_log

KIND_STEP = "step"
KIND_FLOOR = "floor"
KIND_STOP = "stop"
KINDS: tuple[str, ...] = (KIND_STEP, KIND_FLOOR, KIND_STOP)

BASE_START = "start"
BASE_FAILED_ATTEMPT = "failed_attempt"
BASE_VERIFIER = "verifier"
BASES: tuple[str, ...] = (BASE_START, BASE_FAILED_ATTEMPT, BASE_VERIFIER)

DISPATCH_REVIEW = "review"
DISPATCH_BUILD = "build"
DISPATCH_KINDS: tuple[str, ...] = (DISPATCH_REVIEW, DISPATCH_BUILD)

# A task type is `<agent>:<kind>`; the kind is the last `:` part. A build-side
# task type that writes tests has the kind `test-writing`.
TASK_TYPE_SEPARATOR = ":"
TEST_WRITING_TASK_TYPE = "test-writing"

# Evidence files `escalate_tier.py collect` writes and the signals read.
NUMSTAT_FILE = "numstat.txt"
INPUT_SIZE_FILE = "input.size"
RECORDER_FILE = "recorder.json"

# The escalation flag: on only when the env var equals `MODE_ON`. A decision
# row records the flag state as its `mode`, `MODE_ON` or `MODE_OFF`.
ESCALATION_ENV_VAR = "DEV_TEAM_TIER_ESCALATION"
MODE_ON = "on"
MODE_OFF = "off"

# Optional epoch seconds the signals treat as "now". The benchmark sets it to a
# historical case's commit date so a change-history window covers that case's
# own history. Unset, empty, or not a finite number: the signals use the wall clock.
CLOCK_ENV_VAR = "DEV_TEAM_TIER_CLOCK"

SECONDS_PER_DAY = 86400


def task_kind(task_type: str) -> str:
    """The kind of a `<agent>:<kind>` task type: its last `:`-separated part."""
    return task_type.rsplit(TASK_TYPE_SEPARATOR, 1)[-1]


@dataclass(frozen=True)
class Ctx:
    """What a signal may read about one dispatch."""

    agent: str
    skill: str
    task_type: str
    dispatch_kind: str
    scope_files: tuple[str, ...]
    run_id: str
    start_tier: str
    failed_attempt_tier: str | None
    evidence_dir: Path
    clock: Callable[[], float]
    root: Path = field(default_factory=Path.cwd)
    # Reads the log's outcome rows; the caller of a decision supplies one that
    # scans the log once, so every history signal shares that read.
    outcome_reader: Callable[[], list[dict]] | None = None
    # Values one signal computed for this decision, kept for the others.
    memos: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def outcome_rows(self) -> list[dict]:
        """The tier log's outcome rows, in append order."""
        if self.outcome_reader is not None:
            return self.outcome_reader()
        return tier_log.read_rows(self.root, tier_log.KIND_OUTCOME)

    def memo(self, key: str, compute: Callable[[], Any]) -> Any:
        """The value `compute` returned for `key` on this decision's first ask."""
        if key not in self.memos:
            self.memos[key] = compute()
        return self.memos[key]


@dataclass(frozen=True)
class Result:
    """A fired signal. `tier` is set for the floor kind only."""

    id: str
    kind: str
    base: str
    tier: str | None
    evidence: str

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown result kind: {self.kind!r}")
        if self.base not in BASES:
            raise ValueError(f"unknown result base: {self.base!r}")


Signal = Callable[[Ctx], Result | None]
