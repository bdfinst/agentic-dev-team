"""Billing context: reacts to the AppointmentConfirmed event."""

from __future__ import annotations

from dataclasses import dataclass

from clinic.domain.events import AppointmentConfirmed
from clinic.adapters.appointments_sqlite import AppointmentsSqlite


@dataclass
class Invoice:
    appointment_id: str
    insurer: str
    issued: bool = False

    @classmethod
    def for_appointment(cls, event: AppointmentConfirmed, insurer: str) -> Invoice:
        """Create the Invoice that follows an event."""
        return cls(event.appointment_id, insurer)

    def issue(self) -> None:
        """Mark the Invoice as issued."""
        self.issued = True
