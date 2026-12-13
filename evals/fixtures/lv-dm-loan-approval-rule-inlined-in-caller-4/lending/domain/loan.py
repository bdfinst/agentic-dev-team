"""Loan aggregate: affordability rules and the approval lifecycle."""

from __future__ import annotations

from enum import Enum


class LoanStatus(Enum):
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"


class Loan:
    MAX_DEBT_RATIO = 0.4
    APPROVAL_FRACTION = 0.8

    def __init__(
        self, loan_id: str, requested_amount: float, monthly_income: float, monthly_debt: float
    ) -> None:
        if monthly_income <= 0:
            raise ValueError("monthly income must be positive")
        self._loan_id = loan_id
        self._requested_amount = requested_amount
        self._monthly_income = monthly_income
        self._monthly_debt = monthly_debt
        self._status = LoanStatus.SUBMITTED

    @property
    def loan_id(self) -> str:
        return self._loan_id

    @property
    def status(self) -> LoanStatus:
        return self._status

    @property
    def requested_amount(self) -> float:
        return self._requested_amount

    @property
    def monthly_income(self) -> float:
        return self._monthly_income

    @property
    def monthly_debt(self) -> float:
        return self._monthly_debt

    @property
    def is_submitted(self) -> bool:
        return self._status is LoanStatus.SUBMITTED

    @property
    def debt_ratio(self) -> float:
        return self.monthly_debt / self.monthly_income

    @property
    def approved_amount(self) -> float:
        return self.requested_amount * self.APPROVAL_FRACTION

    def is_affordable(self) -> bool:
        return self.debt_ratio <= self.MAX_DEBT_RATIO

    def monthly_headroom(self) -> float:
        return self.monthly_income * self.MAX_DEBT_RATIO - self.monthly_debt

    def approve(self) -> None:
        if not self.is_submitted:
            raise ValueError("only a submitted loan can be approved")
        if not self.is_affordable():
            raise ValueError("the applicant cannot afford this loan")
        self._status = LoanStatus.APPROVED

    def reject(self) -> None:
        if not self.is_submitted:
            raise ValueError("only a submitted loan can be rejected")
        self._status = LoanStatus.REJECTED
