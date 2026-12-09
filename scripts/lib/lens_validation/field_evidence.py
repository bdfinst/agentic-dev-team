"""Field evidence: how often each lens's category shows up in recorded real reviews.

A lens that catches only errors and is rare there can run occasionally instead of
in every review. The evidence is JSON lines, one review per line as
`{"review_id": ..., "categories": [...]}`. The `categories` are lens names, the
`agent` names of the lenses that reported a finding in that review, so a lens's
share is the fraction of reviews that list its own name.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from model_effort.errors import UsageError


@dataclass(frozen=True)
class FieldEvidence:
    """How many recorded reviews there were, and how many listed each lens name.

    A review's `categories` are the names of the lenses (agents) that reported a
    finding in it; a lens's share is the fraction of reviews listing its name.
    """

    review_count: int
    category_counts: Counter[str]

    def share(self, category: str) -> float | None:
        """The share of reviews listing `category`; `None` with no reviews, never 0."""
        if self.review_count == 0:
            return None
        return self.category_counts[category] / self.review_count

    def __add__(self, other: FieldEvidence) -> FieldEvidence:
        """The evidence of both sets of reviews taken together."""
        return FieldEvidence(
            self.review_count + other.review_count,
            self.category_counts + other.category_counts,
        )


def parse_field_evidence(lines: Iterable[str]) -> FieldEvidence:
    """Read JSON lines of `{"review_id": ..., "categories": [...]}`; blank lines are skipped.

    Raises:
        ValueError: a line is not a JSON object with a list of category names;
            the message gives the line number.
    """
    review_count = 0
    counts: Counter[str] = Counter()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        counts.update(_categories(number, line))
        review_count += 1
    return FieldEvidence(review_count, counts)


def load_field_evidence(paths: Sequence[Path]) -> FieldEvidence | None:
    """The evidence of the files at `paths` pooled; `None` when there are none.

    Raises:
        UsageError: a file cannot be read or has a line that is not a review.
            The message names the file.
    """
    evidence = None
    for path in paths:
        try:
            read = parse_field_evidence(path.read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError) as error:
            raise UsageError(f"cannot read field evidence {path}: {error}") from error
        except ValueError as error:
            raise UsageError(f"field evidence {path}: {error}") from error
        evidence = read if evidence is None else evidence + read
    return evidence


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
