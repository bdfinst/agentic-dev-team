"""Events the timekeeping context publishes for the payments context."""

from __future__ import annotations

from dataclasses import dataclass
from payroll.adapters.timesheets_sqlite import TimesheetsSqlite


@dataclass(frozen=True)
class TimesheetApproved:
    timesheet_id: str
    hours: float
