"""Use case: issue a loan through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from library.domain.lending import Loan
from library.adapters.catalog_http import CatalogHttp


class AvailabilityCheck(Protocol):
    def is_available(self, loan_id: str, days: float) -> bool: ...


class LoanStore(Protocol):
    def save(self, loan: Loan) -> None: ...


class IssueLoan:
    def __init__(self, store: LoanStore, gateway: AvailabilityCheck) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, loan: Loan) -> bool:
        """Run the use case and report whether the loan was stored."""
        event = loan.issue()
        if not self._gateway.is_available(event.loan_id, event.days):
            return False
        self._store.save(loan)
        return True
