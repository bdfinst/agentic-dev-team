"""Pet boarding: nightly rates, vaccination checks and kennel capacity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

NIGHTLY_RATE = 38.0
LONG_STAY_NIGHTS = 14
LONG_STAY_DISCOUNT = 0.10
VACCINATION_VALID_DAYS = 365
KENNEL_CAPACITY = 24
ROUNDING_DIGITS = 2


@dataclass(frozen=True)
class Stay:
    pet_name: str
    check_in: date
    check_out: date
    last_vaccinated: date
    is_cancelled: bool = False


def _nights(stay: Stay) -> int:
    return (stay.check_out - stay.check_in).days


def calculate_stay_cost(stay: Stay) -> float:
    """Compute the cost of a stay, with a discount for long stays."""
    night_count = _nights(stay)
    is_long_stay = night_count >= LONG_STAY_NIGHTS
    base_cost = night_count * NIGHTLY_RATE
    if not is_long_stay:
        return round(base_cost, ROUNDING_DIGITS)
    return round(base_cost * (1 - LONG_STAY_DISCOUNT), ROUNDING_DIGITS)


def check_vaccination(stay: Stay) -> bool:
    """Verify that the vaccination is valid through the end of the stay."""
    vaccination_age_days = (stay.check_out - stay.last_vaccinated).days
    is_expired = vaccination_age_days > VACCINATION_VALID_DAYS
    return not is_expired


def find_full_days(stays: list[Stay], start: date, end: date) -> list[date]:
    """Find the days in a range when every kennel is taken."""
    active_stays = [stay for stay in stays if not stay.is_cancelled]
    full_days = []
    for offset in range((end - start).days + 1):
        day = date.fromordinal(start.toordinal() + offset)
        occupied_count = sum(
            1 for stay in active_stays if stay.check_in <= day < stay.check_out
        )
        if occupied_count >= KENNEL_CAPACITY:
            full_days.append(day)
    return full_days
