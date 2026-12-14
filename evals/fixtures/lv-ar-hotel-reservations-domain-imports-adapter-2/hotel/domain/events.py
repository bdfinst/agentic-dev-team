"""Events the reservations context publishes for the housekeeping context."""

from __future__ import annotations

from dataclasses import dataclass
from hotel.adapters.reservations_sqlite import ReservationsSqlite


@dataclass(frozen=True)
class ReservationGuaranteed:
    reservation_id: str
    nights: float
