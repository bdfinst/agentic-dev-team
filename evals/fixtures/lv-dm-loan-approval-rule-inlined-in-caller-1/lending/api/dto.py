"""Response shapes for loans."""

from __future__ import annotations

from lending.domain.loan import Loan


def to_loan_dto(loan: Loan) -> dict:
    """Build the response body for a loan."""
    return {
        "id": loan.loan_id,
        "status": loan.status.value,
        "debt_ratio": loan.monthly_debt / loan.monthly_income,
        "approved": loan.approved_amount,
        "affordable": loan.is_affordable(),
    }
