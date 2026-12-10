# Spec: Daily streak tracker

## Acceptance criteria

1. A check-in on the day after the last check-in extends the streak by one day.
2. A check-in after a gap of more than one day starts a new streak of one day.
3. A second check-in on the same day leaves the streak unchanged.
4. A check-in dated before the last check-in is refused with `StreakError("date in the past")`.
5. `badge(streak_length)` returns "gold" for 100 days or more, "silver" for 30 days or more, "bronze" for 7 days or more, and `None` below that.
6. A user may use at most 2 streak freezes; a third is refused with `StreakError("no freezes left")`.
7. `days_until_badge(streak_length)` returns how many more days the next badge needs, or 0 once the streak reaches gold.

## Scenarios

```gherkin
Scenario: A missed day resets the streak
  Given a streak of 10 days last checked in on Monday
  When the user checks in on Thursday
  Then the streak is 1 day

Scenario: The third freeze is refused
  Given a user who has used 2 freezes
  When the user uses another freeze
  Then it is refused with "no freezes left"
```

## Plan — files to change

- `src/streak_tracker.py` — implement check-ins, freezes and badges.
- `tests/test_streak_tracker.py` — cover all seven criteria and both scenarios.
