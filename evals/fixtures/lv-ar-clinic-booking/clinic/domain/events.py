"""Events the scheduling context publishes for the billing context."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AppointmentConfirmed:
    appointment_id: str
    minutes: float
