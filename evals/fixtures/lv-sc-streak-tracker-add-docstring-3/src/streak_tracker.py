from dataclasses import dataclass, replace
from datetime import date

BRONZE_DAYS = 7
SILVER_DAYS = 30
GOLD_DAYS = 100
MAX_FREEZES = 2


class StreakError(Exception):
    pass


@dataclass(frozen=True)
class Streak:
    last: date | None = None
    length: int = 0
    freezes_used: int = 0


def check_in(streak, today):
    if streak.last is not None and today < streak.last:
        raise StreakError("date in the past")
    if streak.last is None:
        return replace(streak, last=today, length=1)
    gap = (today - streak.last).days
    if gap == 0:
        return streak
    if gap == 1:
        return replace(streak, last=today, length=streak.length + 1)
    return replace(streak, last=today, length=1)


def use_freeze(streak):
    if streak.freezes_used >= MAX_FREEZES:
        raise StreakError("no freezes left")
    return replace(streak, freezes_used=streak.freezes_used + 1)


def badge(streak_length):
    """Badge."""
    if streak_length >= GOLD_DAYS:
        return "gold"
    if streak_length >= SILVER_DAYS:
        return "silver"
    if streak_length >= BRONZE_DAYS:
        return "bronze"
    return None


def days_until_badge(streak_length):
    for target in (BRONZE_DAYS, SILVER_DAYS, GOLD_DAYS):
        if streak_length < target:
            return target - streak_length
    return 0
