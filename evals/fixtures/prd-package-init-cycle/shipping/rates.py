"""Price a parcel with one carrier."""
from __future__ import annotations

from shipping.carriers import CARRIERS, Carrier


class ParcelTooHeavy(Exception):
    pass


def quote(carrier_code: str, weight_kg: int) -> int:
    carrier: Carrier = CARRIERS[carrier_code]
    if weight_kg > carrier.max_kg:
        raise ParcelTooHeavy(f"{carrier.code}: {weight_kg} kg > {carrier.max_kg} kg")
    return carrier.base_cents + carrier.per_kg_cents * weight_kg
