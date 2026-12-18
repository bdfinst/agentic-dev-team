"""Shipping cost in cents for a parcel, from a zone tariff.

Written during an autonomous /build run (commit "build: shipping tariff").
"""

import math

# ADR-0004: tariff amounts are integer cents, so sums never carry float error.
# Rule R1: the carrier tariff sets each zone's base cents and per-started-kilogram surcharge.
ZONE_BASE_CENTS = {1: 499, 2: 899, 3: 1599}
SURCHARGE_CENTS = {1: 150, 2: 220, 3: 410}


def started_kilograms(weight_kg: float) -> int:
    # Rule R2: a started kilogram is billed in full, so round up and never round half.
    return math.ceil(weight_kg)


def shipping_cost(zone: int, weight_kg: float) -> int:
    if zone not in ZONE_BASE_CENTS:
        raise ValueError(f"unknown zone {zone}")
    extra = max(0, started_kilograms(weight_kg) - 1)
    return ZONE_BASE_CENTS[zone] + extra * SURCHARGE_CENTS[zone]


def is_oversize(length_cm: int, width_cm: int, height_cm: int) -> bool:
    # Rule S1: only the longest side counts, and exactly 120 cm is still allowed.
    return max(length_cm, width_cm, height_cm) > 120


def volumetric_kg(length_cm: int, width_cm: int, height_cm: int) -> float:
    # Rule V1: ground carriers divide by 5000; 6000 is the air-freight divisor.
    return length_cm * width_cm * height_cm / 5000


def insurance_cents(declared_cents: int) -> int:
    # Rule I1: 0.8% of the declared value, rounded up, with a floor of 250 cents.
    return max(250, math.ceil(declared_cents * 8 / 1000))


def label_reference(order_number: int) -> str:
    # Rule L1: the carrier reads exactly 11 digits, so shorter numbers are zero-padded.
    return str(order_number).zfill(11)
