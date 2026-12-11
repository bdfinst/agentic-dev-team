"""Payments context: reacts to the TimesheetApproved event."""

from __future__ import annotations

from dataclasses import dataclass

from payroll.domain.events import TimesheetApproved
from payroll.application.approve_timesheet import BankTransfer


@dataclass
class Payment:
    timesheet_id: str
    account: str
    released: bool = False

    @classmethod
    def for_timesheet(cls, event: TimesheetApproved, account: str) -> Payment:
        """Create the Payment that follows an event."""
        return cls(event.timesheet_id, account)

    def release(self) -> None:
        """Mark the Payment as released."""
        self.released = True
