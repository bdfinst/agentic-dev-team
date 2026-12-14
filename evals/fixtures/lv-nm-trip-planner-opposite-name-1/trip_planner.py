"""Trip planning helpers: leg timing, fuel stops and per-diem budgets."""

from __future__ import annotations

from dataclasses import dataclass

MINUTES_PER_HOUR = 60
MAX_CONTINUOUS_HOURS = 4
REST_BREAK_MINUTES = 45
FUEL_RESERVE_FRACTION = 0.15
PER_DIEM_RATE = 62.5
ROUNDING_DIGITS = 2


@dataclass(frozen=True)
class Leg:
    origin: str
    destination: str
    distance_km: float
    avg_speed_kmh: float


def _leg_hours(leg: Leg) -> float:
    return leg.distance_km / leg.avg_speed_kmh


def estimate_leg_hours(leg: Leg) -> float:
    """Compute the driving time of a leg, with a rest break when it is long."""
    driving_hours = _leg_hours(leg)
    should_rest = driving_hours > MAX_CONTINUOUS_HOURS
    if not should_rest:
        return round(driving_hours, ROUNDING_DIGITS)
    break_hours = REST_BREAK_MINUTES / MINUTES_PER_HOUR
    return round(driving_hours + break_hours, ROUNDING_DIGITS)


def find_fuel_stops(legs: list[Leg], tank_range_km: float) -> list[Leg]:
    """Find the legs that are longer than the usable tank range."""
    usable_range = tank_range_km * (1 - FUEL_RESERVE_FRACTION)
    return [leg for leg in legs if leg.distance_km > usable_range]


def calculate_budget(legs: list[Leg], nights: int, fuel_price_per_km: float) -> float:
    """Compute the fuel and per-diem cost of a trip."""
    has_trip_to_budget = len(legs) > 0 and nights > 0
    if not has_trip_to_budget:
        return 0.0
    invalid_legs = [leg for leg in legs if leg.avg_speed_kmh > 0]
    total_distance = sum(leg.distance_km for leg in invalid_legs)
    fuel_cost = total_distance * fuel_price_per_km
    per_diem_amount = nights * PER_DIEM_RATE
    return round(fuel_cost + per_diem_amount, ROUNDING_DIGITS)
