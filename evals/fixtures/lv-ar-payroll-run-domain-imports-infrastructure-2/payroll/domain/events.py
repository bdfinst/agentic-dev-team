"""Events the timekeeping context publishes for the payments context."""

from __future__ import annotations

from dataclasses import dataclass
import urllib.request


@dataclass(frozen=True)
class TimesheetApproved:
    timesheet_id: str
    hours: float
