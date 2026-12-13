"""plugins/dev-team/scripts/lib/tier_signals/input_signals.py — input-size and history signals.

`context-overflow` reads `input.size` (characters, written by
`escalate_tier.py collect`). It stops the dispatch when the input exceeds the
usable part of the context window. Every ladder tier shares one window, so no
tier holds an input another cannot: the signal never moves a dispatch up. A
missing, empty, or non-integer file means the signal does not fire.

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

# Source: the Anthropic models overview
# (platform.claude.com/docs/en/models/overview), checked 2026-12-12: haiku 5.5,
# sonnet 5.5, and opus 5.5 each have a 1M-token context window. The same
# tokenizer gives about 2.5 characters per token, so the window is about 2.5M
# characters. The 40% ceiling comes from the `context-loading-protocol` skill.
CONTEXT_WINDOW_TOKENS = 1_000_000
USABLE_FRACTION_PERCENT = 40
CHARS_PER_TOKEN = 2.5

PRIOR_FAILURES_THRESHOLD = 2
PRIOR_WINDOW_DAYS = 7
CONTEXT_OVERFLOW_ID = "context-overflow"


def usable_chars() -> int:
    """Characters of input a dispatch at any ladder tier may carry."""
    return int(CONTEXT_WINDOW_TOKENS * USABLE_FRACTION_PERCENT / 100 * CHARS_PER_TOKEN)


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
    """Stop when the input exceeds the usable context window. Only a ladder
    tier has a known window, so any other model is left alone."""
    size = _read_input_size(ctx.evidence_dir)
    if (
        size is None
        or ctx.start_tier not in tier_ladder.LADDER
        or size <= usable_chars()
    ):
        return None
    return contract.Result(
        CONTEXT_OVERFLOW_ID,
        contract.KIND_STOP,
        contract.BASE_START,
        None,
        f"input {size} chars exceeds the usable context window of {usable_chars()} chars",
    )


PRIOR_FAILURE_ID = "prior-failure"


def prior_failure(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when this task type failed at its start tier `PRIOR_FAILURES_THRESHOLD` times in the window."""
    oldest = ctx.clock() - PRIOR_WINDOW_DAYS * contract.SECONDS_PER_DAY
    failures = [
        row
        for row in tier_log.read_rows(ctx.root, tier_log.KIND_OUTCOME)
        if row["task_type"] == ctx.task_type
        and row["tier"] == ctx.start_tier
        and row["result"] == tier_attempts.RESULT_FAIL
        and isinstance(row["ts"], (int, float))
        and row["ts"] >= oldest
    ]
    if len(failures) < PRIOR_FAILURES_THRESHOLD:
        return None
    return contract.Result(
        PRIOR_FAILURE_ID,
        contract.KIND_STEP,
        contract.BASE_START,
        None,
        f"{len(failures)} failures of {ctx.task_type} at {ctx.start_tier} "
        f"in {PRIOR_WINDOW_DAYS} days",
    )


SIGNALS = [context_overflow, prior_failure]
