"""Scheduling context: the appointment and the rule for confirm it."""

from __future__ import annotations

from dataclasses import dataclass

from clinic.domain.events import AppointmentConfirmed
from clinic.domain.billing import Invoice


@dataclass
class Appointment:
    appointment_id: str
    minutes: float
    confirmed: bool = False

    def confirm(self) -> AppointmentConfirmed:
        """Mark the appointment as confirmed and return the event that announces it."""
        if self.minutes <= 0:
            raise ValueError("an appointment needs a positive length")
        self.confirmed = True
        return AppointmentConfirmed(self.appointment_id, self.minutes)
