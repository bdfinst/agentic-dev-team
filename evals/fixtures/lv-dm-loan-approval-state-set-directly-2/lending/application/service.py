"""Loan application service: loads a loan, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from lending.domain.loan import Loan, LoanStatus


class LoanRepository(Protocol):
    def get(self, loan_id: str) -> Loan: ...

    def save(self, loan: Loan) -> None: ...

    def all(self) -> list[Loan]: ...


class LoanService:
    def __init__(self, repo: LoanRepository) -> None:
        self._repo = repo

    def find(self, loan_id: str) -> Loan:
        """Return the loan with this id."""
        return self._repo.get(loan_id)

    def approve_loan(self, loan_id: str) -> float:
        """Apply the first change and return the amount that results."""
        loan = self._repo.get(loan_id)
        loan.approve()
        self._repo.save(loan)
        return loan.approved_amount

    def reject_loan(self, loan_id: str) -> None:
        """Apply the second change."""
        loan = self._repo.get(loan_id)
        loan._status = LoanStatus.REJECTED
        self._repo.save(loan)

    def pending(self) -> list[Loan]:
        """Return the loans that are still in their first state."""
        return [loan for loan in self._repo.all() if loan.status is LoanStatus.SUBMITTED]
