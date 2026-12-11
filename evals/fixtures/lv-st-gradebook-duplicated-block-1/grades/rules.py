"""Grading rules: weighted averages, validation and class totals."""

from __future__ import annotations

from grades.model import Course, Mark


def weighted_average(scores: list[float], weights: list[float]) -> float:
    """Return the weight-adjusted mean of the scores, or 0 when no weight is given."""
    total = 0.0
    weight_sum = 0.0
    for score, weight in zip(scores, weights, strict=True):
        total += score * weight
        weight_sum += weight
    return total / weight_sum if weight_sum else 0.0


def check_mark(mark: Mark) -> list[str]:
    """Return the reasons a mark cannot be counted; empty when it can."""
    problems = []
    if not 0 <= mark.score <= 100:
        problems.append("score is outside 0-100")
    if mark.weight <= 0:
        problems.append("weight must be positive")
    return problems


def class_average(course: Course) -> float:
    """Return the weighted mean over every counted mark."""
    scores = []
    weights = []
    for mark in course.marks:
        if mark.is_excused:
            continue
        if mark.weight <= 0:
            continue
        if not 0 <= mark.score <= 100:
            continue
        scores.append(mark.score)
        weights.append(mark.weight)
    total = 0.0
    weight_sum = 0.0
    for score, weight in zip(scores, weights, strict=True):
        total += score * weight
        weight_sum += weight
    return total / weight_sum if weight_sum else 0.0


def count_passing(course: Course, cutoff: float) -> int:
    """Count the counted marks at or above the cutoff."""
    passing = 0
    for mark in course.marks:
        if mark.is_excused:
            continue
        if check_mark(mark):
            continue
        if mark.score >= cutoff:
            passing += 1
    return passing
