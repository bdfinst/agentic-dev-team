"""Letter grades and class statistics for a small course."""

PASS_MARK = 50
HONOR_AVERAGE = 90
MAX_SCORE = 100


def letter_grade(score):
    """Letter for a 0-100 score.

    'A' for 90 and above, 'B' for 80 to 89, 'C' for 70 to 79, 'D' for 60 to 69
    and 'F' below 60. Raises ValueError for a score outside 0 to 100; both 0
    and 100 are valid.
    """
    if score < 0 or score > MAX_SCORE:
        raise ValueError(f"score out of range: {score}")
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 60:
        return "D"
    return "F"


def average(scores):
    """Mean of `scores`, rounded to one decimal.

    Raises ValueError when there are no scores.
    """
    if not scores:
        raise ValueError("no scores")
    total = 0
    for score in scores:
        total += score
    return round(total / len(scores), 1)


def pass_rate(scores):
    """Share of scores at or above PASS_MARK; 0.0 when there are none."""
    if not scores:
        return 0.0
    passed = 0
    for score in scores:
        if score >= PASS_MARK:
            passed += 1
    return passed / len(scores)


def curve(scores, bonus):
    """Add `bonus` points to each score, capped at MAX_SCORE."""
    adjusted = []
    for score in scores:
        adjusted.append(min(score + bonus, MAX_SCORE))
    return adjusted


def report_line(name, score):
    """Row such as 'Ada: 91 (A)'."""
    return f"{name}: {score} ({letter_grade(score)})"


def improved(before, after):
    """True when the later score is higher than the earlier one."""
    return after > before


def honor_roll(scores_by_name):
    """Names whose average is HONOR_AVERAGE or more.

    Each value is a list of scores; a student with no scores is skipped.
    """
    names = []
    for name, scores in scores_by_name.items():
        if not scores:
            continue
        if average(scores) >= HONOR_AVERAGE:
            names.append(name)
    return names
