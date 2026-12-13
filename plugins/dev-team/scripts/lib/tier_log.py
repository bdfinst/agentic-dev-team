"""plugins/dev-team/scripts/lib/tier_log.py — the model-tier decision log.

One append-only JSONL stream, `.claude/metrics/model-tiers.jsonl`, holds three
kinds of row. The kind is derived from the row's exact key set, so no row
carries a discriminator key:

- decision: one per `decide` call (what tier was dispatched and why).
- outcome: one per finished attempt (pass or fail at a tier).
- recorder: one per dispatch, written by the SubagentStop recorder.

A decision row is appended through `append_decision_row`, under a strict lock
that fails the write when it cannot be taken. Outcome and recorder rows go
through `atomic_state.append_line_locked`, a best-effort lock: if the lock
cannot be taken the append proceeds unlocked, so concurrent writers can in
rare cases interleave bytes within a line. Reads skip any line that is not a
complete row of a known kind.
"""

from __future__ import annotations

import functools
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

_HOOKS_LIB_DIR = Path(__file__).resolve().parents[2] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

from artifact_paths import git_toplevel
from atomic_state import LockAcquisitionError, append_line_locked, locked_state

TIER_LOG_RELPATH = Path(".claude") / "metrics" / "model-tiers.jsonl"

KIND_DECISION = "decision"
KIND_OUTCOME = "outcome"
KIND_RECORDER = "recorder"

DECISION_KEYS = (
    "ts",
    "run_id",
    "task_type",
    "dispatch_key",
    "agent",
    "start_tier",
    "dispatch_tier",
    "failed_attempt_tier",
    "escalatable",
    "mode",
    "verdict",
    "signals",
    "signal_errors",
)
OUTCOME_KEYS = ("ts", "run_id", "task_type", "tier", "result")
RECORDER_KEYS = ("dispatch_key", "failed_calls", "edits_by_file", "no_change_turns")

_KIND_BY_KEYS = {
    frozenset(DECISION_KEYS): KIND_DECISION,
    frozenset(OUTCOME_KEYS): KIND_OUTCOME,
    frozenset(RECORDER_KEYS): KIND_RECORDER,
}


GIT_TIMEOUT_SECONDS = 10

DISPATCH_KEY_SEPARATOR = ":"


class DispatchKey(NamedTuple):
    """The key of one dispatch: its run, its agent, and its 1-based number
    among that agent's dispatches in the run."""

    run_id: str
    agent: str
    number: int


def next_dispatch_key(prior_decisions: list[dict], run_id: str, agent: str) -> str:
    """The key of `agent`'s next dispatch in `run_id`: one past the number of
    decision rows `prior_decisions` holds for that run and agent."""
    earlier = sum(
        1
        for row in prior_decisions
        if row["run_id"] == run_id and row["agent"] == agent
    )
    return format_dispatch_key(DispatchKey(run_id, agent, earlier + 1))


def format_dispatch_key(key: DispatchKey) -> str:
    return DISPATCH_KEY_SEPARATOR.join((key.run_id, key.agent, str(key.number)))


def parse_dispatch_key(text: str) -> DispatchKey | None:
    """The key `text` spells (`<run_id>:<agent>:<n>`), or None when it is not one.
    The run ID may hold the separator; the agent name and the number may not."""
    head, _, number = text.rpartition(DISPATCH_KEY_SEPARATOR)
    run_id, _, agent = head.rpartition(DISPATCH_KEY_SEPARATOR)
    if not (run_id and agent and number.isascii() and number.isdecimal()):
        return None
    return DispatchKey(run_id, agent, int(number)) if int(number) >= 1 else None


def resolve_root(root: Path | None = None, cwd: Path | str | None = None) -> Path:
    """The root the tier log lives under: `root` when given, else the git
    toplevel of `cwd` (default: the process cwd), else `cwd` itself. Every
    writer and reader resolves through here, so they agree on one log. Never
    raises."""
    if root is not None:
        return root
    start = Path(cwd) if cwd is not None else Path.cwd()
    return git_toplevel(start, timeout=GIT_TIMEOUT_SECONDS) or start


def tier_log_path(root: Path) -> Path:
    return root / TIER_LOG_RELPATH


def row_kind(row: object) -> str | None:
    """The kind a row's keys name, or None when they match no known schema."""
    if not isinstance(row, dict):
        return None
    return _KIND_BY_KEYS.get(frozenset(row))


def append_row(root: Path, row: dict) -> None:
    """Append `row` to the log under `root`. Raises ValueError for a row whose
    keys are not exactly one known schema, and OSError when the write fails."""
    if row_kind(row) is None:
        raise ValueError(f"row keys match no tier-log schema: {sorted(row)}")
    line = json.dumps(row, separators=(",", ":")) + "\n"
    append_line_locked(tier_log_path(root), line, fail_open=False)


def append_decision_row(root: Path, build_row: Callable[[list[dict]], dict]) -> dict:
    """Append the row `build_row(prior_decision_rows)` returns and return it.
    The read and the append share one lock, so concurrent callers each see
    every earlier row. Raises ValueError for a row that is not a decision row,
    and OSError when the lock or the write fails."""
    path = tier_log_path(root)
    try:
        with locked_state(path, strict=True):
            row = build_row(read_rows(root, KIND_DECISION))
            if row_kind(row) != KIND_DECISION:
                raise ValueError(f"row is not a decision row: {sorted(row)}")
            line = json.dumps(row, separators=(",", ":")) + "\n"
            flags = (
                os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            )
            with os.fdopen(
                os.open(str(path), flags, 0o644), "a", encoding="utf-8"
            ) as f:
                f.write(line)
    except LockAcquisitionError as exc:
        raise OSError(str(exc)) from exc
    return row


def lazy_rows(root: Path, kind: str) -> Callable[[], list[dict]]:
    """A reader of the log's `kind` rows that scans the log on its first call
    and returns that same read on every later call. Callers must not mutate it."""
    return functools.cache(lambda: read_rows(root, kind))


def read_rows(root: Path, kind: str | None = None) -> list[dict]:
    """Every complete row in append order, or only those of `kind`. A missing
    log reads as empty; a malformed or unrecognised line is skipped."""
    try:
        text = tier_log_path(root).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        found_kind = row_kind(row)
        if found_kind is not None and kind in (None, found_kind):
            rows.append(row)
    return rows
