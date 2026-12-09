"""The statistics a lens decision rests on.

`wilson_interval` bounds a rate from a count; `case_outcome` turns the trials of
one arm on one case into caught, not caught or ungradeable. A harness error is a
trial with no gradeable output, so it says nothing about the arm and is never a
miss.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from enum import Enum

from model_effort.outcome import TrialKind

Z_95 = 1.96
# A lens whose unique-catch rate is provably below this earns no place in a default review.
CUT_THRESHOLD = 0.05
# The most finding cases a lens is validated on; a lens still unclear here runs occasionally.
CORPUS_CAP = 200
# Gradeable trials a case needs before any outcome is decided, and matches that make it caught.
MIN_GRADEABLE_TRIALS = 2
MIN_MATCHING_TRIALS = 2


class CaseOutcome(Enum):
    CAUGHT = "caught"
    NOT_CAUGHT = "not caught"
    UNGRADEABLE = "ungradeable"


def wilson_interval(k: int, n: int) -> tuple[float, float]:
    """The 95% two-sided Wilson score interval for `k` successes in `n` trials.

    Raises:
        ValueError: `n` is not positive or `k` is outside 0 to `n`.
    """
    if n <= 0 or not 0 <= k <= n:
        raise ValueError(f"need 0 <= k <= n and n > 0, got k={k}, n={n}")
    rate = k / n
    z_squared = Z_95**2
    scale = 1 + z_squared / n
    centre = (rate + z_squared / (2 * n)) / scale
    half_width = (
        Z_95 * math.sqrt(rate * (1 - rate) / n + z_squared / (4 * n**2)) / scale
    )
    return max(0.0, centre - half_width), min(1.0, centre + half_width)


def case_outcome(trials: Iterable[TrialKind]) -> CaseOutcome:
    """Caught on at least 2 matching trials; ungradeable below 2 gradeable trials."""
    kinds = list(trials)
    gradeable = sum(1 for kind in kinds if kind is not TrialKind.HARNESS_ERROR)
    if gradeable < MIN_GRADEABLE_TRIALS:
        return CaseOutcome.UNGRADEABLE
    matches = sum(1 for kind in kinds if kind is TrialKind.MATCH)
    return (
        CaseOutcome.CAUGHT if matches >= MIN_MATCHING_TRIALS else CaseOutcome.NOT_CAUGHT
    )
