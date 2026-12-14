"""Loan terms: monthly payment, early-payoff penalty and eligibility screening."""

from __future__ import annotations

from dataclasses import dataclass

MONTHS_PER_YEAR = 12
MIN_CREDIT_SCORE = 620
MAX_DEBT_TO_INCOME = 0.43
PAYOFF_PENALTY_RATE = 0.02
PENALTY_WINDOW_MONTHS = 24
ROUNDING_DIGITS = 2


@dataclass(frozen=True)
class Applicant:
    name: str
    credit_score: int
    monthly_income: float
    monthly_debt: float
    is_employed: bool = True


def _debt_ratio(applicant: Applicant) -> float:
    return applicant.monthly_debt / applicant.monthly_income


def calculate_payment(principal: float, annual_rate: float, years: int) -> float:
    """Compute the fixed monthly payment of an amortized loan."""
    monthly_rate = annual_rate / MONTHS_PER_YEAR
    payment_count = years * MONTHS_PER_YEAR
    growth_factor = (1 + monthly_rate) ** payment_count
    return round(
        principal * monthly_rate * growth_factor / (growth_factor - 1), ROUNDING_DIGITS
    )


def check_eligibility(applicant: Applicant) -> bool:
    """Check the credit, income and debt rules for an applicant."""
    has_good_credit = applicant.credit_score >= MIN_CREDIT_SCORE
    has_stable_income = applicant.is_employed and applicant.monthly_income > 0
    return (
        has_good_credit
        and has_stable_income
        and _debt_ratio(applicant) <= MAX_DEBT_TO_INCOME
    )


def estimate_payoff_penalty(balance: float, months_elapsed: int) -> float:
    """Work out the penalty for paying a loan off early."""
    is_early = months_elapsed < PENALTY_WINDOW_MONTHS
    if not is_early:
        return 0.0
    penalty_amount = balance * PAYOFF_PENALTY_RATE
    return round(penalty_amount, ROUNDING_DIGITS)


def summarize_applicants(applicants: list[Applicant]) -> dict[str, int]:
    """Return how many applicants pass the screening and how many do not."""
    approved_applicants = [applicant for applicant in applicants if check_eligibility(applicant)]
    return {"approved": len(approved_applicants), "total": len(applicants)}
