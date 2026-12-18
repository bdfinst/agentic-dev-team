"""Rate rules: weight rounding, surcharges and batch totals."""

from __future__ import annotations

from shipping.model import Parcel

ZONE_RATES = {1: 4.0, 2: 6.5, 3: 9.0}


def round_up_half(kilos: float) -> float:
    """Round a weight up to the next half kilogram."""
    whole = int(kilos)
    rounded = float(whole)
    if kilos > whole:
        rounded += 0.5
    if kilos > whole + 0.5:
        rounded += 0.5
    return rounded


def has_weight(parcel: Parcel) -> bool:
    """Return whether the parcel has a positive weight."""
    return parcel.weight_kg > 0


def has_zone_rate(parcel: Parcel) -> bool:
    """Return whether the parcel's zone has a rate."""
    return parcel.zone in ZONE_RATES


def check_parcel(parcel: Parcel) -> list[str]:
    """Return the reasons a parcel cannot be shipped; empty when it can."""
    problems = []
    if not has_weight(parcel):
        problems.append("weight must be positive")
    if not has_zone_rate(parcel):
        problems.append(f"zone {parcel.zone} is not served")
    return problems


def base_total(parcels: list[Parcel]) -> float:
    """Sum the weight-based charge of every served, weighed, non-oversized parcel."""
    total = 0.0
    for parcel in parcels:
        if not has_weight(parcel):
            continue
        if not has_zone_rate(parcel):
            continue
        if parcel.is_oversized:
            continue
        whole = int(parcel.weight_kg)
        rounded = float(whole)
        if parcel.weight_kg > whole:
            rounded += 0.5
        if parcel.weight_kg > whole + 0.5:
            rounded += 0.5
        total += rounded * ZONE_RATES[parcel.zone]
    return total


def count_surcharged(parcels: list[Parcel]) -> int:
    """Count the shippable parcels that carry a handling surcharge."""
    count = 0
    for parcel in parcels:
        if not has_zone_rate(parcel):
            continue
        if not has_weight(parcel):
            continue
        if parcel.is_fragile or parcel.is_oversized:
            count += 1
    return count
