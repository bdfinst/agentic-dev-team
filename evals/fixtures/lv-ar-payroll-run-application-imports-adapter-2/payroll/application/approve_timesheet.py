"""Use case: approve a timesheet through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from payroll.domain.timekeeping import Timesheet
from payroll.adapters.timesheets_sqlite import TimesheetsSqlite


class BankTransfer(Protocol):
    def send(self, timesheet_id: str, hours: float) -> bool: ...


class TimesheetStore(Protocol):
    def save(self, timesheet: Timesheet) -> None: ...


class ApproveTimesheet:
    def __init__(self, store: TimesheetStore, gateway: BankTransfer) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, timesheet: Timesheet) -> bool:
        """Run the use case and report whether the timesheet was stored."""
        event = timesheet.approve()
        if not self._gateway.send(event.timesheet_id, event.hours):
            return False
        self._store.save(timesheet)
        return True
