"""Housekeeping context: reacts to the ReservationGuaranteed event."""

from __future__ import annotations

from dataclasses import dataclass

from hotel.domain.events import ReservationGuaranteed
from hotel.application.guarantee_reservation import CardGateway


@dataclass
class CleaningTask:
    reservation_id: str
    room: str
    scheduled: bool = False

    @classmethod
    def for_reservation(cls, event: ReservationGuaranteed, room: str) -> CleaningTask:
        """Create the CleaningTask that follows an event."""
        return cls(event.reservation_id, room)

    def schedule(self) -> None:
        """Mark the CleaningTask as scheduled."""
        self.scheduled = True
