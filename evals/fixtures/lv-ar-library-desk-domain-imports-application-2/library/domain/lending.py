"""Lending context: the loan and the rule for issue it."""

from __future__ import annotations

from dataclasses import dataclass

from library.domain.events import LoanIssued
from library.application.issue_loan import AvailabilityCheck


@dataclass
class Loan:
    loan_id: str
    days: float
    issued: bool = False

    def issue(self) -> LoanIssued:
        """Mark the loan as issued and return the event that announces it."""
        if self.days <= 0:
            raise ValueError("a loan needs at least one day")
        self.issued = True
        return LoanIssued(self.loan_id, self.days)
