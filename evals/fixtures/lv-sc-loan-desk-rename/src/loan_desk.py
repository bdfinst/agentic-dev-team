from dataclasses import dataclass, replace
from datetime import date, timedelta

LOAN_PERIOD_DAYS = 14
MAX_ACTIVE_LOANS = 5
MAX_RENEWALS = 2


class LoanError(Exception):
    pass


@dataclass(frozen=True)
class Loan:
    book_id: str
    start: date
    due: date
    renewals: int = 0


def borrow(active, book_id, start):
    if any(loan.book_id == book_id for loan in active):
        raise LoanError("already on loan")
    if len(active) >= MAX_ACTIVE_LOANS:
        raise LoanError("limit reached")
    return Loan(book_id, start, start + timedelta(days=LOAN_PERIOD_DAYS))


def renew(loan):
    if loan.renewals >= MAX_RENEWALS:
        raise LoanError("renewal limit")
    return replace(
        loan,
        due=loan.due + timedelta(days=LOAN_PERIOD_DAYS),
        renewals=loan.renewals + 1,
    )


def overdue_days(loan, today):
    return max((today - loan.due).days, 0)
