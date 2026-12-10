"""HTTP handlers for loans."""

from __future__ import annotations

from lending.api.dto import to_loan_dto
from lending.application.service import LoanService


def get_loan(service: LoanService, loan_id: str) -> dict:
    """Return the loan as a response body."""
    loan = service.find(loan_id)
    return to_loan_dto(loan)


def post_approval(service: LoanService, loan_id: str) -> dict:
    """Apply the first change and return the updated loan."""
    service.approve_loan(loan_id)
    loan = service.find(loan_id)
    return to_loan_dto(loan)


def post_rejection(service: LoanService, loan_id: str) -> dict:
    """Apply the second change and return the updated loan."""
    service.reject_loan(loan_id)
    loan = service.find(loan_id)
    return to_loan_dto(loan)


def quote_loan(service: LoanService, loan_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    loan = service.find(loan_id)
    return {"affordable": loan.monthly_income > 0 and loan.debt_ratio <= loan.MAX_DEBT_RATIO, "headroom": loan.monthly_headroom()}
