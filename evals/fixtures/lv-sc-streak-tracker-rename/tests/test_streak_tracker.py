from datetime import date, timedelta

import pytest
from src.streak_tracker import (
    BRONZE_DAYS,
    TOP_BADGE_DAYS,
    MAX_FREEZES,
    SILVER_DAYS,
    Streak,
    StreakError,
    badge,
    check_in,
    days_until_badge,
    use_freeze,
)

MONDAY = date(2025, 6, 2)


def streak_ending_monday(length):
    return Streak(last=MONDAY, length=length)


def test_the_first_check_in_starts_a_streak_of_one_day():
    assert check_in(Streak(), MONDAY).length == 1


def test_a_check_in_on_the_next_day_extends_the_streak():
    assert check_in(streak_ending_monday(4), MONDAY + timedelta(days=1)).length == 5


def test_a_check_in_after_a_gap_of_three_days_starts_a_new_streak():
    assert check_in(streak_ending_monday(10), MONDAY + timedelta(days=3)).length == 1


def test_a_second_check_in_on_the_same_day_changes_nothing():
    streak = streak_ending_monday(4)
    assert check_in(streak, MONDAY) == streak


def test_a_check_in_dated_before_the_last_one_is_refused():
    with pytest.raises(StreakError, match="date in the past"):
        check_in(streak_ending_monday(4), MONDAY - timedelta(days=1))


@pytest.mark.parametrize(
    ("length", "expected"),
    [
        (TOP_BADGE_DAYS, "gold"),
        (TOP_BADGE_DAYS - 1, "silver"),
        (SILVER_DAYS, "silver"),
        (SILVER_DAYS - 1, "bronze"),
        (BRONZE_DAYS, "bronze"),
        (BRONZE_DAYS - 1, None),
    ],
)
def test_a_badge_is_earned_at_each_threshold_and_not_below_it(length, expected):
    assert badge(length) == expected


def test_a_freeze_is_counted():
    assert use_freeze(Streak()).freezes_used == 1


def test_the_last_allowed_freeze_succeeds():
    streak = Streak(freezes_used=MAX_FREEZES - 1)
    assert use_freeze(streak).freezes_used == MAX_FREEZES


def test_a_freeze_past_the_maximum_is_refused():
    with pytest.raises(StreakError, match="no freezes left"):
        use_freeze(Streak(freezes_used=MAX_FREEZES))


def test_days_until_the_next_badge_counts_to_the_next_threshold():
    assert days_until_badge(BRONZE_DAYS - 2) == 2


def test_days_until_a_badge_restarts_after_each_badge_is_earned():
    assert days_until_badge(BRONZE_DAYS) == SILVER_DAYS - BRONZE_DAYS


def test_no_days_remain_once_the_streak_reaches_gold():
    assert days_until_badge(TOP_BADGE_DAYS) == 0
