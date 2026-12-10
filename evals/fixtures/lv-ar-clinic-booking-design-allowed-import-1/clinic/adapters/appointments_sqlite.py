"""SQLite adapter for the AppointmentStore port."""

from __future__ import annotations

import sqlite3

from clinic.application.book_appointment import AppointmentStore
from clinic.domain.scheduling import Appointment
from clinic.domain.billing import Invoice


class AppointmentsSqlite(AppointmentStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS appointments (id TEXT PRIMARY KEY, minutes REAL, confirmed INTEGER)"
        )

    def save(self, appointment: Appointment) -> None:
        """Insert or replace the stored appointment."""
        self._connection.execute(
            "INSERT OR REPLACE INTO appointments VALUES (?, ?, ?)",
            (appointment.appointment_id, appointment.minutes, int(appointment.confirmed)),
        )
        self._connection.commit()
