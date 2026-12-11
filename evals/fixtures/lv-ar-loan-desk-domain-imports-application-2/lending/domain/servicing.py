"""Servicing context: reacts to the LoanDecided event."""

from __future__ import annotations

from dataclasses import dataclass

from lending.domain.events import LoanDecided
from lending.application.decide_loan import CreditBureau


@dataclass
class Repayment:
    application_id: str
    schedule: str
    started: bool = False

    @classmethod
    def open_for(cls, event: LoanDecided, schedule: str) -> Repayment:
        """Create the Repayment that follows an event."""
        return cls(event.application_id, schedule)

    def start(self) -> None:
        """Mark the Repayment as started."""
        self.started = True
