"""Events the reservations context publishes for the housekeeping context."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReservationGuaranteed:
    reservation_id: str
    nights: float
