"""Timekeeping context: the timesheet and the rule for approve it."""

from __future__ import annotations

from dataclasses import dataclass

from payroll.domain.events import TimesheetApproved
from payroll.domain.payments import Payment


@dataclass
class Timesheet:
    timesheet_id: str
    hours: float
    approved: bool = False

    def approve(self) -> TimesheetApproved:
        """Mark the timesheet as approved and return the event that announces it."""
        if self.hours <= 0:
            raise ValueError("a timesheet needs positive hours")
        self.approved = True
        return TimesheetApproved(self.timesheet_id, self.hours)
