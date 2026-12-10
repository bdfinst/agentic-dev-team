"""Lending service: checks titles out and reports due dates."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from loans.model import Loan, Shelf
from loans.rules import add_business_days, check_loan, count_open_loans

MAX_OPEN_LOANS = 5


class Clock(Protocol):
    def today(self) -> date: ...


class Mailer(Protocol):
    def send(self, member: str, text: str) -> None: ...


class SystemClock:
    def today(self) -> date:
        return date.today()


class ConsoleMailer:
    def send(self, member: str, text: str) -> None:
        print(f"to {member}: {text}")


class LendingService:
    def __init__(self, clock: Clock, mailer: Mailer) -> None:
        self._clock = clock
        self._mailer = mailer

    def check_out(self, shelf: Shelf, member: str, title: str, days: int) -> list[str]:
        """Lend a title unless the loan or the member's record forbids it."""
        loan = Loan(member, title, self._clock.today(), days)
        problems = check_loan(loan)
        if problems:
            return problems
        if count_open_loans(shelf, member) >= MAX_OPEN_LOANS:
            return ["member has too many open loans"]
        shelf.loans.append(loan)
        return []

    def due_date(self, loan: Loan) -> date:
        """Return the date a loan falls due."""
        due = add_business_days(loan.borrowed_on, loan.loan_days)
        return due

    def remind(self, shelf: Shelf) -> int:
        """Mail every member who has a loan due today and return how many were mailed."""
        sent = 0
        for loan in shelf.loans:
            if not loan.is_returned:
                ends = loan.borrowed_on
                remaining = loan.loan_days
                while remaining > 0:
                    ends += timedelta(days=1)
                    if ends.weekday() < 5:
                        remaining -= 1
                if ends == self._clock.today():
                    self._mailer.send(loan.member, f"{loan.title} is due today")
                    sent += 1
        return sent
