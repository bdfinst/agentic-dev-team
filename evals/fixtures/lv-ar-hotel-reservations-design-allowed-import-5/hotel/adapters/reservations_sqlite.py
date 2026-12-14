"""SQLite adapter for the ReservationStore port."""

from __future__ import annotations

import sqlite3

from hotel.application.guarantee_reservation import ReservationStore
from hotel.domain.reservations import Reservation
from hotel.domain.events import ReservationGuaranteed


class ReservationsSqlite(ReservationStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, nights REAL, guaranteed INTEGER)"
        )

    def save(self, reservation: Reservation) -> None:
        """Insert or replace the stored reservation."""
        self._connection.execute(
            "INSERT OR REPLACE INTO reservations VALUES (?, ?, ?)",
            (reservation.reservation_id, reservation.nights, int(reservation.guaranteed)),
        )
        self._connection.commit()
