"""plugins/dev-team/scripts/lib/tier_attempts.py — failed-attempt counting and
the next-attempt rule.

A run is one step's attempt sequence; its outcome rows (in append order) are
the only state. `consecutive_failed_attempts` is the single counter: both
`next-attempt` and the `gate-failed-twice` signal read it.

Attempts 1 and 2 run at the start tier; each further failed attempt runs one
tier up, capped at opus. Hand-off follows the first failed attempt at opus
that a raise reached, or the second failed attempt at opus for an opus start.
"""

from __future__ import annotations

from dataclasses import dataclass

from tier_ladder import LADDER, OPUS, raise_one

RESULT_PASS = "pass"
RESULT_FAIL = "fail"
RESULTS: tuple[str, ...] = (RESULT_PASS, RESULT_FAIL)

ACTION_TIER = "tier"
ACTION_HANDOFF = "handoff"

ATTEMPTS_AT_START_TIER = 2


@dataclass(frozen=True)
class NextAttempt:
    action: str
    tier: str


def consecutive_failed_attempts(outcomes: list[dict]) -> int:
    """Failures at the end of `outcomes` (one run's rows, append order)."""
    count = 0
    for row in reversed(outcomes):
        if row["result"] != RESULT_FAIL:
            break
        count += 1
    return count


def _tier_of_attempt(start: str, attempt: int) -> str:
    tier = start
    for _ in range(max(0, attempt - ATTEMPTS_AT_START_TIER)):
        tier = raise_one(tier)
    return tier


def next_attempt(start: str, failed_attempts: int) -> NextAttempt:
    """What follows `failed_attempts` (>= 1) consecutive failures from `start`."""
    failed_tier = _tier_of_attempt(start, failed_attempts)
    handoff = failed_tier == OPUS and (
        start != OPUS or failed_attempts >= ATTEMPTS_AT_START_TIER
    )
    if handoff:
        return NextAttempt(ACTION_HANDOFF, failed_tier)
    return NextAttempt(ACTION_TIER, _tier_of_attempt(start, failed_attempts + 1))


def next_attempt_for_run(outcomes: list[dict], escalation_on: bool) -> NextAttempt:
    """Next action for one run's outcome rows. Raises ValueError when the run
    has no rows, already passed, or (escalation on) did not start on the ladder."""
    if not outcomes:
        raise ValueError("no outcome rows for this run")
    failed_attempts = consecutive_failed_attempts(outcomes)
    if failed_attempts == 0:
        raise ValueError("the run's last attempt passed; the run is over")
    if not escalation_on:
        return NextAttempt(ACTION_TIER, outcomes[-1]["tier"])
    start = outcomes[0]["tier"]
    if start not in LADDER:
        raise ValueError(f"run started on a tier off the ladder: {start!r}")
    return next_attempt(start, failed_attempts)
