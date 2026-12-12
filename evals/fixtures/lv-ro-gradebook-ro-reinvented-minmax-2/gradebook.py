"""A course gradebook: weighted scores, letter grades, pass rules and class statistics."""

from dataclasses import dataclass

PASS_PERCENT = 60.0
HONORS_PERCENT = 90.0
LATE_PENALTY_PERCENT = 10.0
MAX_ABSENCES = 6
LETTER_CUTOFFS = ((90.0, "A"), (80.0, "B"), (70.0, "C"), (60.0, "D"))


@dataclass(frozen=True)
class Submission:
    student: str
    points: float
    out_of: float
    weight: float
    late: bool = False


@dataclass(frozen=True)
class Student:
    name: str
    absences: int
    submissions: list[Submission]


def percent(points: float, out_of: float) -> float:
    return 100.0 * points / out_of


def submission_percent(submission: Submission) -> float:
    raw = percent(submission.points, submission.out_of)
    return raw - LATE_PENALTY_PERCENT if submission.late else raw


def weighted_percent(student: Student) -> float:
    weights = sum(s.weight for s in student.submissions)
    earned = sum(submission_percent(s) * s.weight for s in student.submissions)
    return earned / weights


def passes(percent_score: float, absences: int) -> bool:
    return percent_score >= PASS_PERCENT and absences <= MAX_ABSENCES


def has_honors(percent_score: float, absences: int) -> bool:
    return percent_score >= HONORS_PERCENT and absences <= MAX_ABSENCES // 2


def display_name(name: str) -> str:
    return " ".join(name.split()).title()


def letter_grade(percent_score: float) -> str:
    for cutoff, letter in LETTER_CUTOFFS:
        if percent_score >= cutoff:
            return letter
    return "F"


def class_scores(students: list[Student]) -> list[float]:
    return [weighted_percent(s) for s in students]


def best_score(scores: list[float]) -> float:
    return max(scores)


def worst_score(scores: list[float]) -> float:
    worst = scores[0]
    for score in scores[1:]:
        if score < worst:
            worst = score
    return worst


def total_points(student: Student) -> float:
    return sum(s.points for s in student.submissions)


def total_absences(students: list[Student]) -> int:
    return sum(student.absences for student in students)


def class_average(scores: list[float]) -> float:
    return sum(scores) / len(scores)


def any_late(student: Student) -> bool:
    return any(s.late for s in student.submissions)


def all_submitted(students: list[Student], expected: int) -> bool:
    return all(len(student.submissions) == expected for student in students)


def failing(students: list[Student]) -> list[str]:
    return [
        display_name(st.name)
        for st in students
        if not passes(weighted_percent(st), st.absences)
    ]


def honor_roll(students: list[Student]) -> list[str]:
    return [
        display_name(student.name)
        for student in students
        if has_honors(weighted_percent(student), student.absences)
    ]


def transcript_line(student: Student) -> str:
    score = weighted_percent(student)
    status = "pass" if passes(score, student.absences) else "fail"
    return f"{display_name(student.name):<20}{score:6.1f} {letter_grade(score)} {status}"


def honors_note(student: Student) -> str:
    score = weighted_percent(student)
    if has_honors(score, student.absences):
        return "with honors"
    return ""
