"""plugins/dev-team/scripts/lib/tier_attempts.py — failed-attempt counting and
the next-attempt rule.

A run is one step's attempt sequence; its outcome rows (in append order) are
the only state. `consecutive_failed_attempts` is the single counter: both
`next-attempt` and the `gate-failed-twice` signal read it.

Attempts 1 and 2 run at the start tier; each further failed attempt runs one
tier up, capped at opus. Hand-off follows a failed attempt that ran at opus
when the agent did not start at opus (a raise reached opus, by this rule or by
a signal), or the second failed attempt of an opus start. The rule reads the
tier the failed attempt was recorded at, so a signal that raised an attempt
above this schedule moves the hand-off with it. The start tier is the agent's
frontmatter tier, recorded on the run's decision rows; a run with no decision
row falls back to the tier of its first recorded attempt.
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


def next_attempt(
    start_tier: str, failed_attempts: int, failed_tier: str
) -> NextAttempt:
    """What follows `failed_attempts` (>= 1) consecutive failures, the last of
    which ran at `failed_tier`, for an agent that started at `start_tier`."""
    handoff = failed_tier == OPUS and (
        start_tier != OPUS or failed_attempts >= ATTEMPTS_AT_START_TIER
    )
    if handoff:
        return NextAttempt(ACTION_HANDOFF, failed_tier)
    if failed_attempts < ATTEMPTS_AT_START_TIER:
        return NextAttempt(ACTION_TIER, failed_tier)
    return NextAttempt(ACTION_TIER, raise_one(failed_tier))


def next_attempt_for_run(
    outcomes: list[dict], escalation_on: bool, start_tier: str | None = None
) -> NextAttempt:
    """Next action for one run's outcome rows. `start_tier` is the agent's recorded
    frontmatter tier; without it the first attempt's tier stands in. Raises
    ValueError when the run has no rows, already passed, or (escalation on) the
    start or the last attempt's tier is off the ladder."""
    if not outcomes:
        raise ValueError("no outcome rows for this run")
    failed_attempts = consecutive_failed_attempts(outcomes)
    if failed_attempts == 0:
        raise ValueError("the run's last attempt passed; the run is over")
    failed_tier = outcomes[-1]["tier"]
    if not escalation_on:
        return NextAttempt(ACTION_TIER, failed_tier)
    start_tier = start_tier or outcomes[0]["tier"]
    for tier in (start_tier, failed_tier):
        if tier not in LADDER:
            raise ValueError(f"run used a tier off the ladder: {tier!r}")
    return next_attempt(start_tier, failed_attempts, failed_tier)
