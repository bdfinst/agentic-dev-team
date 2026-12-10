"""Reservations context: the reservation and the rule for guarantee it."""

from __future__ import annotations

from dataclasses import dataclass

from hotel.domain.events import ReservationGuaranteed
from hotel.domain.housekeeping import CleaningTask


@dataclass
class Reservation:
    reservation_id: str
    nights: float
    guaranteed: bool = False

    def guarantee(self) -> ReservationGuaranteed:
        """Mark the reservation as guaranteed and return the event that announces it."""
        if self.nights <= 0:
            raise ValueError("a reservation needs at least one night")
        self.guaranteed = True
        return ReservationGuaranteed(self.reservation_id, self.nights)
