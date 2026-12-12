"""plugins/dev-team/scripts/lib/tier_signals/attempt_signals.py — after-attempt signals.

Every signal here runs when a retry or a later dispatch is decided, so each
raises from the failed attempt's tier (`BASE_FAILED_ATTEMPT`, which falls back
to the start tier when the caller names none).

`schema-invalid` reads `validator.exit`: status 1 is a schema failure; 0 is
valid; any other status (a validator crash) or an unreadable file does not fire.

`gate-failed-twice` counts consecutive `fail` outcome rows (written by
`record-outcome`) for `ctx.run_id`, through the same counter `next-attempt`
uses. A gate is tests or typecheck; either failing makes the attempt fail.
"""

from __future__ import annotations

from pathlib import Path

import tier_attempts
import tier_log
from tier_signals import contract

VALIDATOR_EXIT_FILE = "validator.exit"
VALIDATOR_EXIT_SCHEMA_INVALID = 1

SCHEMA_INVALID_ID = "schema-invalid"
GATE_FAILED_TWICE_ID = "gate-failed-twice"

CONSECUTIVE_FAILURES = 2


def _read_exit_status(evidence_dir: Path) -> int | None:
    try:
        return int(
            (evidence_dir / VALIDATOR_EXIT_FILE).read_text(encoding="utf-8").strip()
        )
    except (OSError, ValueError):
        return None


def _step_up(signal_id: str, evidence: str) -> contract.Result:
    return contract.Result(
        signal_id, contract.KIND_STEP, contract.BASE_FAILED_ATTEMPT, None, evidence
    )


def schema_invalid(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when the validator rejected the attempt's output."""
    status = _read_exit_status(ctx.evidence_dir)
    if status != VALIDATOR_EXIT_SCHEMA_INVALID:
        return None
    return _step_up(SCHEMA_INVALID_ID, f"validator exit status {status}")


def gate_failed_twice(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when this run's last two attempts both failed."""
    outcomes = [
        row
        for row in tier_log.read_rows(ctx.root or Path.cwd(), tier_log.KIND_OUTCOME)
        if row["run_id"] == ctx.run_id
    ]
    failed = tier_attempts.consecutive_failed_attempts(outcomes)
    if failed < CONSECUTIVE_FAILURES:
        return None
    return _step_up(GATE_FAILED_TWICE_ID, f"{failed} consecutive failed attempts")


SIGNALS = [schema_invalid, gate_failed_twice]
