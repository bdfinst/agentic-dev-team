"""plugins/dev-team/scripts/lib/tier_log.py — the model-tier decision log.

One append-only JSONL stream, `.claude/metrics/model-tiers.jsonl`, holds three
kinds of row. The kind is derived from the row's exact key set, so no row
carries a discriminator key:

- decision: one per `decide` call (what tier was dispatched and why).
- outcome: one per finished attempt (pass or fail at a tier).
- recorder: one per dispatch, written by the SubagentStop recorder.

Appends go through `atomic_state.append_line_locked`, so concurrent writers
never interleave bytes within a line. Reads skip any line that is not a
complete row of a known kind.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_HOOKS_LIB_DIR = Path(__file__).resolve().parents[2] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

from atomic_state import append_line_locked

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
    "start",
    "dispatch",
    "failed_attempt_tier",
    "escalatable",
    "escalation",
    "outcome",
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
