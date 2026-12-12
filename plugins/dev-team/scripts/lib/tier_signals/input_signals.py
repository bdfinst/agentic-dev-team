"""plugins/dev-team/scripts/lib/tier_signals/input_signals.py — input-size and history signals.

`context-overflow` reads `input.size` (characters, written by
`escalate_tier.py collect`). A missing, empty, or non-integer file means the
signal does not fire.
"""

from __future__ import annotations

from pathlib import Path

import tier_ladder
from tier_signals import contract

# Window facts come from the `context-loading-protocol` skill: a 200K window,
# or 1M on a 1M-window model, with context kept under 40% of the window. The
# repo records no per-alias window, so haiku and sonnet take the 200K window
# and opus the 1M window; correct this table when an alias's window differs.
USABLE_FRACTION_PERCENT = 40
CHARS_PER_TOKEN = 4
TIER_WINDOW_TOKENS = {
    tier_ladder.HAIKU: 200_000,
    tier_ladder.SONNET: 200_000,
    tier_ladder.OPUS: 1_000_000,
}

INPUT_SIZE_FILE = "input.size"  # keep in sync with escalate_tier.INPUT_SIZE_FILE
CONTEXT_OVERFLOW_ID = "context-overflow"


def usable_chars(tier: str) -> int:
    """Characters of input a dispatch at `tier` may carry."""
    return TIER_WINDOW_TOKENS[tier] * USABLE_FRACTION_PERCENT // 100 * CHARS_PER_TOKEN


def _read_input_size(evidence_dir: Path) -> int | None:
    try:
        text = (evidence_dir / INPUT_SIZE_FILE).read_text(encoding="utf-8").strip()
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


SIGNALS = [context_overflow]
