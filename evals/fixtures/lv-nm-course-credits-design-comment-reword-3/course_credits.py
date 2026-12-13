"""Course credits: grade points, standing and graduation checks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

CREDITS_TO_GRADUATE = 120
HONORS_GPA = 3.5
PROBATION_GPA = 2.0
FULL_TIME_CREDITS = 12
ROUNDING_DIGITS = 2
FAILING_GRADE = "F"
GRADE_POINTS = {"A": 4.0, "B": 3.0, "C": 2.0, "D": 1.0, FAILING_GRADE: 0.0}


class Standing(Enum):
    HONORS = "honors"
    GOOD = "good"
    PROBATION = "probation"


class Load(Enum):
    FULL_TIME = "full-time"
    PART_TIME = "part-time"


@dataclass(frozen=True)
class Enrollment:
    course: str
    credits: int
    grade: str
    is_withdrawn: bool = False


def _counted(enrollments: list[Enrollment]) -> list[Enrollment]:
    return [enrollment for enrollment in enrollments if not enrollment.is_withdrawn]


def calculate_gpa(enrollments: list[Enrollment]) -> float:
    """Compute the credit-weighted grade point average."""
    counted_courses = _counted(enrollments)
    quality_points = sum(
        GRADE_POINTS[enrollment.grade] * enrollment.credits for enrollment in counted_courses
    )
    total_credits = sum(enrollment.credits for enrollment in counted_courses)
    return round(quality_points / total_credits, ROUNDING_DIGITS)


def compute_standing(enrollments: list[Enrollment]) -> Standing:
    """Check the academic standing implied by the grade point average."""
    gpa_value = calculate_gpa(enrollments)
    is_honors = gpa_value >= HONORS_GPA
    if is_honors:
        return Standing.HONORS
    return Standing.PROBATION if gpa_value < PROBATION_GPA else Standing.GOOD


def find_missing_credits(enrollments: list[Enrollment]) -> int:
    """Look up how many credits remain before the student can graduate."""
    earned_credits = sum(
        enrollment.credits for enrollment in _counted(enrollments) if enrollment.grade != FAILING_GRADE
    )
    remaining_credits = CREDITS_TO_GRADUATE - earned_credits
    return max(remaining_credits, 0)


def compute_load(enrollments: list[Enrollment]) -> Load:
    """Return the load class from the credits taken this term."""
    term_credits = sum(enrollment.credits for enrollment in _counted(enrollments))
    has_full_load = term_credits >= FULL_TIME_CREDITS and term_credits > 0
    return Load.FULL_TIME if has_full_load else Load.PART_TIME
