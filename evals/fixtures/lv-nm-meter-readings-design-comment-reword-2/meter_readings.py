"""Utility meter readings: usage, tiered billing and outlier detection."""

from __future__ import annotations

from dataclasses import dataclass

TIER_ONE_LIMIT_KWH = 300
TIER_ONE_RATE = 0.11
TIER_TWO_RATE = 0.17
OUTLIER_FACTOR = 3.0
FIXED_CHARGE = 8.75
ROUNDING_DIGITS = 2


@dataclass(frozen=True)
class Reading:
    meter_id: str
    previous_kwh: float
    current_kwh: float
    is_estimated: bool = False


def _usage_kwh(reading: Reading) -> float:
    return reading.current_kwh - reading.previous_kwh


def calculate_bill(reading: Reading) -> float:
    """Compute the bill for one reading with a lower first tier."""
    usage_kwh = _usage_kwh(reading)
    has_second_tier = usage_kwh > TIER_ONE_LIMIT_KWH
    if not has_second_tier:
        return round(usage_kwh * TIER_ONE_RATE + FIXED_CHARGE, ROUNDING_DIGITS)
    tier_two_kwh = usage_kwh - TIER_ONE_LIMIT_KWH
    tier_two_amount = tier_two_kwh * TIER_TWO_RATE
    return round(
        TIER_ONE_LIMIT_KWH * TIER_ONE_RATE + tier_two_amount + FIXED_CHARGE,
        ROUNDING_DIGITS,
    )


def find_outliers(readings: list[Reading]) -> list[str]:
    """Look up the meters whose usage is far above the average of the batch."""
    measured_readings = [reading for reading in readings if not reading.is_estimated]
    average_usage = sum(_usage_kwh(reading) for reading in measured_readings) / len(
        measured_readings
    )
    return [
        reading.meter_id
        for reading in measured_readings
        if _usage_kwh(reading) > average_usage * OUTLIER_FACTOR
    ]


def check_rollover(reading: Reading) -> bool:
    """Check whether the meter counter wrapped around since the last reading."""
    is_backwards = reading.current_kwh < reading.previous_kwh
    return is_backwards and not reading.is_estimated
