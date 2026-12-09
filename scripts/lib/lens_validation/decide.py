"""What a lens's metrics say its place in the roster should be.

The rule runs in a fixed order and the first match decides. Each decision carries
the reason text the decision log reuses verbatim. Field evidence says how often a
lens's category shows up in real reviews; a lens that catches only errors and is
rare there can run occasionally instead of in every review.
"""

from __future__ import annotations

from dataclasses import dataclass

from .metrics import LensMetrics

KEEP = "keep"
CUT = "cut"
RUN_OCCASIONALLY = "run-occasionally"
AMBIGUOUS = "ambiguous"
DECISIONS = (KEEP, CUT, RUN_OCCASIONALLY, AMBIGUOUS)

# A lens whose unique-catch rate is provably below this earns no place in a default review.
CUT_THRESHOLD = 0.05
# The most finding cases a lens is validated on; a lens still unclear here runs occasionally.
CORPUS_CAP = 200
# How much larger the next corpus is than the one that left the decision open.
CORPUS_GROWTH_FACTOR = 2
# A category in fewer than this share of recorded reviews is rare.
RARE_SHARE_LIMIT = 0.10
ERROR_SEVERITY = "error"

# Reason templates; `{threshold}` is CUT_THRESHOLD as a percentage.
REASON_CUT = "unique-catch upper bound below {threshold}"
REASON_KEEP = (
    "unique-catch lower bound at or above {threshold}, with fewer "
    "false positives than {baseline}"
)
REASON_FALSE_POSITIVES = "false positives"
REASON_RARE = "rare"
REASON_CAP_REACHED = "cap reached"
REASON_EXTEND = (
    "unique-catch interval straddles {threshold}; extend the corpus to "
    "{next_size} finding cases"
)
REASON_NO_FINDING_CASE = "no gradeable finding case yet"
REASON_NO_CLEAN_CASE = "no gradeable clean case"


@dataclass(frozen=True)
class Decision:
    """`next_corpus_size` is set only for `ambiguous`: the finding-case count to extend the corpus to."""

    kind: str
    reason: str
    next_corpus_size: int | None = None


def decide(metrics: LensMetrics, field_share: float | None) -> Decision:
    """The decision for `metrics`, by the first rule that applies.

    1. `cut` when the unique-catch upper bound is below the cut threshold.
    2. `keep` when the lower bound is at or above it and the lens has fewer
       false positives than the stronger baseline.
    3. `run-occasionally` for false positives when the lower bound is at or above it.
       With no gradeable clean case there are no false-positive rates to
       compare, so that lens is `ambiguous` instead, ahead of this rule.
    4. `run-occasionally` as rare when the lens has a unique catch, every one at
       error severity, and `field_share` is below the rare limit. A `field_share`
       of `None` is no data and skips this rule.
    5. `run-occasionally` with the cap reached when the corpus is at the cap.
    6. `ambiguous`, naming the next corpus size.
    """
    lower, upper = metrics.unique_rate_interval
    threshold = f"{CUT_THRESHOLD:.0%}"
    if upper < CUT_THRESHOLD:
        return Decision(CUT, REASON_CUT.format(threshold=threshold))
    if lower >= CUT_THRESHOLD:
        if metrics.clean_case_count == 0:
            return Decision(AMBIGUOUS, REASON_NO_CLEAN_CASE)
        if _has_fewer_false_positives(metrics):
            return Decision(
                KEEP,
                REASON_KEEP.format(
                    threshold=threshold, baseline=metrics.stronger_baseline
                ),
            )
        return Decision(RUN_OCCASIONALLY, REASON_FALSE_POSITIVES)
    if _is_rare_error_lens(metrics, field_share):
        return Decision(RUN_OCCASIONALLY, REASON_RARE)
    if metrics.corpus_finding_case_count >= CORPUS_CAP:
        return Decision(RUN_OCCASIONALLY, REASON_CAP_REACHED)
    return _ambiguous_decision(metrics, threshold)


def _has_fewer_false_positives(metrics: LensMetrics) -> bool:
    lens, baseline = (
        metrics.lens_false_positive_rate,
        metrics.baseline_false_positive_rate,
    )
    return lens is not None and baseline is not None and lens < baseline


def _is_rare_error_lens(metrics: LensMetrics, field_share: float | None) -> bool:
    return (
        metrics.unique_catches >= 1
        and set(metrics.unique_severities) == {ERROR_SEVERITY}
        and field_share is not None
        and field_share < RARE_SHARE_LIMIT
    )


def _ambiguous_decision(metrics: LensMetrics, threshold: str) -> Decision:
    if metrics.gradeable_finding_case_count == 0:
        return Decision(AMBIGUOUS, REASON_NO_FINDING_CASE)
    next_size = min(
        CORPUS_GROWTH_FACTOR * metrics.corpus_finding_case_count, CORPUS_CAP
    )
    return Decision(
        AMBIGUOUS,
        REASON_EXTEND.format(threshold=threshold, next_size=next_size),
        next_size,
    )
