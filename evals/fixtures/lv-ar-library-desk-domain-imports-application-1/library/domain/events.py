"""Events the lending context publishes for the notices context."""

from __future__ import annotations

from dataclasses import dataclass
from library.application.issue_loan import AvailabilityCheck


@dataclass(frozen=True)
class LoanIssued:
    loan_id: str
    days: float
