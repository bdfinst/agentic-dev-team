from datetime import date, timedelta

import pytest
from src.loan_desk import (
    LOAN_PERIOD_DAYS,
    MAX_ACTIVE_LOANS,
    MAX_RENEWALS,
    Loan,
    LoanError,
    borrow,
    overdue_days,
    renew,
)

START = date(2025, 3, 3)


def active_loans(count):
    return [
        Loan(f"book-{number}", START, START + timedelta(days=LOAN_PERIOD_DAYS))
        for number in range(count)
    ]


def test_a_loan_is_due_the_loan_period_after_it_starts():
    loan = borrow([], "dune", START)
    assert loan.due == START + timedelta(days=LOAN_PERIOD_DAYS)


def test_a_member_below_the_limit_can_borrow():
    loan = borrow(active_loans(MAX_ACTIVE_LOANS - 1), "dune", START)
    assert loan.book_id == "dune"


def test_a_member_at_the_limit_is_refused():
    with pytest.raises(LoanError, match="limit reached"):
        borrow(active_loans(MAX_ACTIVE_LOANS), "dune", START)


def test_a_book_the_member_already_holds_is_refused():
    with pytest.raises(LoanError, match="already on loan"):
        borrow(active_loans(2), "book-1", START)


def test_a_renewal_moves_the_due_date_out_by_one_loan_period():
    loan = renew(borrow([], "dune", START))
    assert loan.due == START + timedelta(days=2 * LOAN_PERIOD_DAYS)


def test_a_renewal_is_counted():
    loan = renew(borrow([], "dune", START))
    assert loan.renewals == 1


def test_the_last_allowed_renewal_succeeds():
    loan = borrow([], "dune", START)
    for _ in range(MAX_RENEWALS):
        loan = renew(loan)
    assert loan.renewals == MAX_RENEWALS


def test_a_renewal_past_the_limit_is_refused():
    loan = borrow([], "dune", START)
    for _ in range(MAX_RENEWALS):
        loan = renew(loan)
    with pytest.raises(LoanError, match="renewal limit"):
        renew(loan)


def test_a_loan_returned_on_its_due_date_is_not_overdue():
    loan = borrow([], "dune", START)
    assert overdue_days(loan, loan.due) == 0


def test_a_loan_three_days_late_is_three_days_overdue():
    loan = borrow([], "dune", START)
    assert overdue_days(loan, loan.due + timedelta(days=3)) == 3


def test_a_loan_before_its_due_date_is_not_overdue():
    loan = borrow([], "dune", START)
    assert overdue_days(loan, START) == 0
