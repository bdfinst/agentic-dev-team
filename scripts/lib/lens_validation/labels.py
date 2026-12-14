"""The labels of the baseline arms and the agent the correctness baseline takes."""

from __future__ import annotations

GENERALIST_LABEL = "B-generalist"
CORRECTNESS_LABEL = "B-correctness"
BASELINE_LABELS = frozenset({GENERALIST_LABEL, CORRECTNESS_LABEL})
# The agent whose model, effort and prompt the correctness baseline takes.
BASELINE_AGENT = "correctness-review"


def is_correctness_baseline(lens: str) -> bool:
    """Whether `lens` is `correctness-review`, so it is B-correctness and not compared against it."""
    return lens == BASELINE_AGENT
