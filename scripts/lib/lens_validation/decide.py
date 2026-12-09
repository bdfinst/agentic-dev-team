"""What a lens's metrics say its place in the roster should be.

The rule runs in a fixed order and the first match decides. Each decision carries
the reason text the decision log reuses verbatim. Field evidence says how often a
lens's category shows up in real reviews; a lens that catches only errors and is
rare there can run occasionally instead of in every review.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .stats import CORPUS_CAP, CUT_THRESHOLD, LensMetrics

KEEP = "keep"
CUT = "cut"
RUN_OCCASIONALLY = "run-occasionally"
AMBIGUOUS = "ambiguous"

REASON_FALSE_POSITIVES = "false positives"
REASON_RARE = "rare"
REASON_CAP_REACHED = "cap reached"

# A category in fewer than this share of recorded reviews is rare.
RARE_SHARE_LIMIT = 0.10
ERROR_SEVERITY = "error"


@dataclass(frozen=True)
class Decision:
    """`next_corpus_size` is set only for `ambiguous`: the finding-case count to extend the corpus to."""

    decision: str
    reason: str
    next_corpus_size: int | None = None


@dataclass(frozen=True)
class FieldEvidence:
    """How many recorded reviews there were, and how many listed each category."""

    reviews: int
    category_counts: Mapping[str, int]

    def share(self, category: str) -> float | None:
        """The share of reviews listing `category`; `None` with no reviews, never 0."""
        if self.reviews == 0:
            return None
        return self.category_counts.get(category, 0) / self.reviews

    def __add__(self, other: FieldEvidence) -> FieldEvidence:
        """The evidence of both sets of reviews taken together."""
        counts = dict(self.category_counts)
        for category, count in other.category_counts.items():
            counts[category] = counts.get(category, 0) + count
        return FieldEvidence(self.reviews + other.reviews, counts)


def parse_field_evidence(lines: Iterable[str]) -> FieldEvidence:
    """Read JSON lines of `{"review_id": ..., "categories": [...]}`; blank lines are skipped.

    Raises:
        ValueError: a line is not a JSON object with a list of category names;
            the message gives the line number.
    """
    reviews = 0
    counts: dict[str, int] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        for category in _categories(number, line):
            counts[category] = counts.get(category, 0) + 1
        reviews += 1
    return FieldEvidence(reviews, counts)


def _categories(number: int, line: str) -> set[str]:
    try:
        review = json.loads(line)
    except json.JSONDecodeError as error:
        raise ValueError(f"line {number} is not valid JSON: {error}") from error
    categories = review.get("categories") if isinstance(review, dict) else None
    if not isinstance(categories, list) or not all(
        isinstance(category, str) for category in categories
    ):
        raise ValueError(
            f'line {number} is not an object with a "categories" list of names'
        )
    return set(categories)


def decide(metrics: LensMetrics, field_share: float | None) -> Decision:
    """The decision for `metrics`, by the first rule that applies.

    1. `cut` when the unique-catch upper bound is below the cut threshold.
    2. `keep` when the lower bound is at or above it and the lens has fewer
       false positives than the stronger baseline.
    3. `run-occasionally` for false positives when the lower bound is at or above it.
    4. `run-occasionally` as rare when the lens has a unique catch, every one at
       error severity, and `field_share` is below the rare limit. A `field_share`
       of `None` is no data and skips this rule.
    5. `run-occasionally` with the cap reached when the corpus is at the cap.
    6. `ambiguous`, naming the next corpus size.
    """
    lower, upper = metrics.interval
    threshold = f"{CUT_THRESHOLD:.0%}"
    if upper < CUT_THRESHOLD:
        return Decision(CUT, f"unique-catch upper bound below {threshold}")
    if lower >= CUT_THRESHOLD:
        if _fewer_false_positives(metrics):
            return Decision(
                KEEP,
                f"unique-catch lower bound at or above {threshold}, with fewer "
                f"false positives than {metrics.stronger_baseline}",
            )
        return Decision(RUN_OCCASIONALLY, REASON_FALSE_POSITIVES)
    if _rare_errors(metrics, field_share):
        return Decision(RUN_OCCASIONALLY, REASON_RARE)
    if metrics.finding_cases >= CORPUS_CAP:
        return Decision(RUN_OCCASIONALLY, REASON_CAP_REACHED)
    return _ambiguous(metrics, threshold)


def _fewer_false_positives(metrics: LensMetrics) -> bool:
    lens, baseline = (
        metrics.lens_false_positive_rate,
        metrics.baseline_false_positive_rate,
    )
    return lens is not None and baseline is not None and lens < baseline


def _rare_errors(metrics: LensMetrics, field_share: float | None) -> bool:
    return (
        metrics.unique_catches >= 1
        and set(metrics.unique_severities) == {ERROR_SEVERITY}
        and field_share is not None
        and field_share < RARE_SHARE_LIMIT
    )


def _ambiguous(metrics: LensMetrics, threshold: str) -> Decision:
    if metrics.finding_cases == 0:
        return Decision(AMBIGUOUS, "no gradeable finding case yet")
    next_size = min(2 * metrics.finding_cases, CORPUS_CAP)
    return Decision(
        AMBIGUOUS,
        f"unique-catch interval straddles {threshold}; extend the corpus to "
        f"{next_size} finding cases",
        next_size,
    )
