"""SQLite adapter for the ApplicationStore port."""

from __future__ import annotations

import sqlite3

from lending.application.decide_loan import ApplicationStore
from lending.domain.underwriting import Application
from lending.domain.events import LoanDecided


class ApplicationsSqlite(ApplicationStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS applications (id TEXT PRIMARY KEY, requested REAL, decided INTEGER)"
        )

    def save(self, application: Application) -> None:
        """Insert or replace the stored application."""
        self._connection.execute(
            "INSERT OR REPLACE INTO applications VALUES (?, ?, ?)",
            (application.application_id, application.requested, int(application.decided)),
        )
        self._connection.commit()
