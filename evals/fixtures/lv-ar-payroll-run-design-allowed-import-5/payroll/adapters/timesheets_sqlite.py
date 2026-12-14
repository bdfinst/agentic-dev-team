"""SQLite adapter for the TimesheetStore port."""

from __future__ import annotations

import sqlite3

from payroll.application.approve_timesheet import TimesheetStore
from payroll.domain.timekeeping import Timesheet
from payroll.domain.events import TimesheetApproved


class TimesheetsSqlite(TimesheetStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS timesheets (id TEXT PRIMARY KEY, hours REAL, approved INTEGER)"
        )

    def save(self, timesheet: Timesheet) -> None:
        """Insert or replace the stored timesheet."""
        self._connection.execute(
            "INSERT OR REPLACE INTO timesheets VALUES (?, ?, ?)",
            (timesheet.timesheet_id, timesheet.hours, int(timesheet.approved)),
        )
        self._connection.commit()
