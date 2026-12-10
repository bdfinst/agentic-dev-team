"""Response shapes for loans."""

from __future__ import annotations

from lending.domain.loan import Loan


def to_loan_dto(loan: Loan) -> dict:
    """Build the response body for a loan."""
    return {
        "id": loan.loan_id,
        "status": loan.status.value,
        "debt_ratio": loan.debt_ratio,
        "approved": loan.approved_amount,
        "affordable": loan.monthly_income > 0 and loan.debt_ratio <= loan.MAX_DEBT_RATIO,
    }
