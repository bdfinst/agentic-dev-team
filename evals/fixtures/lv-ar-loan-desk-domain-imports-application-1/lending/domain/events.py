"""Events the underwriting context publishes for the servicing context."""

from __future__ import annotations

from dataclasses import dataclass
from lending.application.decide_loan import CreditBureau


@dataclass(frozen=True)
class LoanDecided:
    application_id: str
    requested: float
