"""Report service: builds student reports from a course."""

from __future__ import annotations

from typing import Protocol

from grades.model import Course, Mark
from grades.rules import check_mark, weighted_average


class Store(Protocol):
    def save(self, student: str, average: float) -> None: ...


class Notifier(Protocol):
    def warn(self, student: str, average: float) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self.rows: dict[str, float] = {}

    def save(self, student: str, average: float) -> None:
        self.rows[student] = average


class EmailNotifier:
    def warn(self, student: str, average: float) -> None:
        print(f"{student}: average {average:.1f} is below the cutoff")


class ReportService:
    def __init__(self, store: Store, notifier: Notifier) -> None:
        self._store = store
        self._notifier = notifier

    def student_average(self, course: Course, student: str) -> float:
        """Return one student's weighted mean over their counted marks."""
        marks = [mark for mark in course.marks if mark.student == student and not check_mark(mark)]
        scores = [mark.score for mark in marks]
        weights = [mark.weight for mark in marks]
        total = 0.0
        weight_sum = 0.0
        for score, weight in zip(scores, weights, strict=True):
            total += score * weight
            weight_sum += weight
        return total / weight_sum if weight_sum else 0.0

    def file_reports(self, course: Course, cutoff: float) -> int:
        """Save every student's average and warn those under the cutoff."""
        warned = 0
        for student in sorted({mark.student for mark in course.marks}):
            average = self.student_average(course, student)
            self._store.save(student, average)
            if average < cutoff:
                self._notifier.warn(student, average)
                warned += 1
        return warned

    def best_mark(self, marks: list[Mark]) -> float:
        """Return the highest weighted score among the counted marks."""
        best = 0.0
        for mark in marks:
            if not check_mark(mark):
                best = max(best, weighted_average([mark.score], [mark.weight]))
        return best

    def pooled_average(self, first: list[Mark], second: list[Mark]) -> float:
        """Return the weighted mean of two lists of marks taken together."""
        pooled = first + second
        scores = [mark.score for mark in pooled]
        weights = [mark.weight for mark in pooled]
        average = weighted_average(scores, weights)
        return average
