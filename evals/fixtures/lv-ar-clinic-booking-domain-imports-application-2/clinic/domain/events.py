"""Events the scheduling context publishes for the billing context."""

from __future__ import annotations

from dataclasses import dataclass
from clinic.application.book_appointment import Calendar


@dataclass(frozen=True)
class AppointmentConfirmed:
    appointment_id: str
    minutes: float
