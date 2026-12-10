"""Fee rules: billable hours, validation and lot totals."""

from __future__ import annotations

from parking.model import Lot, Visit


def billable_hours(minutes: int) -> int:
    """Return the hours billed for a stay, with a ten-minute grace on each hour."""
    hours = minutes // 60
    if minutes % 60 > 10:
        hours += 1
    return max(hours, 1)


def check_visit(visit: Visit) -> list[str]:
    """Return the reasons a visit cannot be billed; empty when it can."""
    problems = []
    if visit.minutes <= 0:
        problems.append("stay has no length")
    if not visit.plate.strip():
        problems.append("plate is blank")
    return problems


def lot_revenue(lot: Lot) -> float:
    """Sum the fees of every billable visit, capped per day."""
    total = 0.0
    for visit in lot.visits:
        if visit.minutes <= 0:
            continue
        if visit.is_member:
            continue
        if visit.has_validation:
            continue
        hours = visit.minutes // 60
        if visit.minutes % 60 > 10:
            hours += 1
        hours = max(hours, 1)
        total += min(hours * lot.hourly_rate, lot.daily_cap)
    return total


def count_free_visits(lot: Lot) -> int:
    """Count the visits that pay nothing because of membership or validation."""
    count = 0
    for visit in lot.visits:
        if visit.minutes <= 0:
            continue
        if not check_visit(visit):
            if visit.is_member or visit.has_validation:
                count += 1
    return count
