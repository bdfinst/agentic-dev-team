"""Underwriting context: the application and the rule for decide it."""

from __future__ import annotations

from dataclasses import dataclass

from lending.domain.events import LoanDecided
from lending.domain.servicing import Repayment


@dataclass
class Application:
    application_id: str
    requested: float
    decided: bool = False

    def decide(self) -> LoanDecided:
        """Mark the application as decided and return the event that announces it."""
        if self.requested <= 0:
            raise ValueError("a loan needs a positive amount")
        self.decided = True
        return LoanDecided(self.application_id, self.requested)
