"""Notices context: reacts to the LoanIssued event."""

from __future__ import annotations

from dataclasses import dataclass

from library.domain.events import LoanIssued
from library.domain.lending import Loan


@dataclass
class Reminder:
    loan_id: str
    channel: str
    sent: bool = False

    @classmethod
    def for_loan(cls, event: LoanIssued, channel: str) -> Reminder:
        """Create the Reminder that follows an event."""
        return cls(event.loan_id, channel)

    def send(self) -> None:
        """Mark the Reminder as sent."""
        self.sent = True
