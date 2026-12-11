"""Use case: confirm a appointment through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from clinic.domain.scheduling import Appointment
from clinic.adapters.appointments_sqlite import AppointmentsSqlite


class Calendar(Protocol):
    def reserve(self, appointment_id: str, minutes: float) -> bool: ...


class AppointmentStore(Protocol):
    def save(self, appointment: Appointment) -> None: ...


class BookAppointment:
    def __init__(self, store: AppointmentStore, gateway: Calendar) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, appointment: Appointment) -> bool:
        """Run the use case and report whether the appointment was stored."""
        event = appointment.confirm()
        if not self._gateway.reserve(event.appointment_id, event.minutes):
            return False
        self._store.save(appointment)
        return True
