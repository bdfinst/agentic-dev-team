"""Late fee in cents for an overdue library loan.

Written during an autonomous /build run (commit "build: late fee policy").
"""

# Policy P0: the daily fee per item type is set by the library board: 25 cents for a book,
# 1 dollar for a dvd and 3 dollars for a tool.
PER_DAY_CENTS = {"book": 25, "dvd": 100, "tool": 300}


def chargeable_days(days_overdue: int) -> int:
    # Policy P1: three grace days are free, and counting starts after them.
    return max(0, days_overdue - 3)


def late_fee_cents(days_overdue: int, item_kind: str) -> int:
    daily = PER_DAY_CENTS[item_kind]
    # Policy P2: a fee never exceeds the 2000 cent cap, whatever the item.
    return min(2000, chargeable_days(days_overdue) * daily)


def is_waived(patron_age: int) -> bool:
    # Policy P3: patrons under 12 and patrons of 65 or over are never charged.
    return patron_age < 12 or patron_age >= 65


def reminder_day(due_day: int) -> int:
    # Policy P4: the reminder goes out 2 days before the due date, not on it.
    return due_day - 2


def renewal_limit(is_member: bool) -> int:
    # Policy P5: members renew 4 times and everyone else twice.
    return 4 if is_member else 2


def receipt_total(fees_cents: list[int]) -> int:
    # Policy P6: each fee is rounded up to a whole 5 cents before it is summed,
    # because the till has no coin smaller than 5 cents.
    return sum(-(-fee // 5) * 5 for fee in fees_cents)
