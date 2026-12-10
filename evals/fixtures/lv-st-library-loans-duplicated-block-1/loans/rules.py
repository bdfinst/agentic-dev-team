"""Lending rules: business-day arithmetic, validation and shelf totals."""

from __future__ import annotations

from datetime import date, timedelta

from loans.model import Loan, Shelf


def add_business_days(start: date, days: int) -> date:
    """Return the date that falls the given number of business days after `start`."""
    current = start
    remaining = days
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def check_loan(loan: Loan) -> list[str]:
    """Return the reasons a loan cannot be recorded; empty when it can."""
    problems = []
    if loan.loan_days <= 0:
        problems.append("loan length must be positive")
    if not loan.member.strip():
        problems.append("member is blank")
    return problems


def overdue_titles(shelf: Shelf, today: date) -> list[str]:
    """List the titles of loans that are past due and still out."""
    titles = []
    for loan in shelf.loans:
        if loan.is_returned:
            continue
        if loan.loan_days <= 0:
            continue
        current = loan.borrowed_on
        remaining = loan.loan_days
        while remaining > 0:
            current += timedelta(days=1)
            if current.weekday() < 5:
                remaining -= 1
        if current >= today:
            continue
        titles.append(loan.title)
    return titles


def count_open_loans(shelf: Shelf, member: str) -> int:
    """Count the loans a member still has out."""
    count = 0
    for loan in shelf.loans:
        if loan.is_returned:
            continue
        if loan.member != member:
            continue
        if not check_loan(loan):
            count += 1
    return count
