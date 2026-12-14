"""Gradebook data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from grades.rules import weighted_average


@dataclass(frozen=True)
class Mark:
    student: str
    score: float
    weight: float
    is_excused: bool = False


@dataclass
class Course:
    name: str
    marks: list[Mark] = field(default_factory=list)
