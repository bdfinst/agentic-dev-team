"""Shipping data types."""

from __future__ import annotations

from dataclasses import dataclass
from shipping.rules import round_up_half


@dataclass(frozen=True)
class Parcel:
    weight_kg: float
    zone: int
    is_fragile: bool = False
    is_oversized: bool = False


@dataclass(frozen=True)
class Quote:
    parcel: Parcel
    price: float
