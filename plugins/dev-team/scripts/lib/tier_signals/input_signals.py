"""plugins/dev-team/scripts/lib/tier_signals/input_signals.py — input-size and history signals.

`context-overflow` reads `input.size` (characters, written by
`escalate_tier.py collect`). A missing, empty, or non-integer file means the
signal does not fire.

`prior-failure` counts `fail` outcome rows (written by `record-outcome`) in the
tier log for this task type at the start tier, inside the last
`PRIOR_WINDOW_DAYS` days (a row exactly that old counts), using
`ctx.clock`. Failures from the current run count too.
"""

from __future__ import annotations

from pathlib import Path

import tier_attempts
import tier_ladder
import tier_log
from tier_signals import contract

# The 40% ceiling comes from the `context-loading-protocol` skill, which names
# 200K and 1M windows. The repo records no per-alias window, so the table below
# holds assumptions pending measurement, recorded 2026-12-12: haiku and sonnet
# 200K, opus 1M. No source names these three aliases' windows. Measure each alias
# (the largest input a dispatch at that tier accepts) and replace the figure with
# the measured one and its source.
USABLE_FRACTION_PERCENT = 40
CHARS_PER_TOKEN = 4
TIER_WINDOW_TOKENS = {
    tier_ladder.HAIKU: 200_000,
    tier_ladder.SONNET: 200_000,
    tier_ladder.OPUS: 1_000_000,
}

PRIOR_FAILURES = 2
PRIOR_WINDOW_DAYS = 7
CONTEXT_OVERFLOW_ID = "context-overflow"


def usable_chars(tier: str) -> int:
    """Characters of input a dispatch at `tier` may carry."""
    return TIER_WINDOW_TOKENS[tier] * USABLE_FRACTION_PERCENT // 100 * CHARS_PER_TOKEN


def _read_input_size(evidence_dir: Path) -> int | None:
    try:
        text = (
            (evidence_dir / contract.INPUT_SIZE_FILE)
            .read_text(encoding="utf-8")
            .strip()
        )
        return int(text)
    except (OSError, ValueError):
        return None


def context_overflow(ctx: contract.Ctx) -> contract.Result | None:
    """Fit when the input exceeds the start tier's usable window; stop when no tier holds it."""
    size = _read_input_size(ctx.evidence_dir)
    if size is None or ctx.start not in tier_ladder.LADDER:
        return None
    if size <= usable_chars(ctx.start):
        return None
    for tier in tier_ladder.LADDER:
        if size <= usable_chars(tier):
            return contract.Result(
                CONTEXT_OVERFLOW_ID,
                contract.KIND_FIT,
                contract.BASE_START,
                tier,
                f"input {size} chars exceeds {ctx.start} usable {usable_chars(ctx.start)}; "
                f"{tier} holds it",
            )
    return contract.Result(
        CONTEXT_OVERFLOW_ID,
        contract.KIND_STOP,
        contract.BASE_START,
        None,
        f"input {size} chars exceeds every tier (largest usable {usable_chars(tier_ladder.OPUS)})",
    )


PRIOR_FAILURE_ID = "prior-failure"


def prior_failure(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when this task type failed at its start tier `PRIOR_FAILURES` times in the window."""
    oldest = ctx.clock() - PRIOR_WINDOW_DAYS * contract.SECONDS_PER_DAY
    failures = [
        row
        for row in tier_log.read_rows(ctx.root, tier_log.KIND_OUTCOME)
        if row["task_type"] == ctx.task_type
        and row["tier"] == ctx.start
        and row["result"] == tier_attempts.RESULT_FAIL
        and isinstance(row["ts"], (int, float))
        and row["ts"] >= oldest
    ]
    if len(failures) < PRIOR_FAILURES:
        return None
    return contract.Result(
        PRIOR_FAILURE_ID,
        contract.KIND_STEP,
        contract.BASE_START,
        None,
        f"{len(failures)} failures of {ctx.task_type} at {ctx.start} "
        f"in {PRIOR_WINDOW_DAYS} days",
    )


SIGNALS = [context_overflow, prior_failure]
