# Spec: Library loan desk

## Acceptance criteria

1. A member may hold at most 5 active loans; a sixth is refused with `LoanError("limit reached")`.
2. A loan is due 14 days after it starts.
3. A book the member already holds cannot be borrowed again: it is refused with `LoanError("already on loan")`.
4. `renew(loan)` moves the due date out by one loan period and counts the renewal; a loan may be renewed at most 2 times, and a third renewal is refused with `LoanError("renewal limit")`.
5. `overdue_days(loan, today)` returns the whole days past the due date, or 0 when the loan is not overdue.

## Scenarios

```gherkin
Scenario: A sixth loan is refused
  Given a member with 5 active loans
  When the member borrows another book
  Then the loan is refused with "limit reached"

Scenario: A third renewal is refused
  Given a loan that has been renewed twice
  When the member renews it again
  Then the renewal is refused with "renewal limit"
```

## Plan — files to change

- `src/loan_desk.py` — implement borrowing, renewing and overdue days.
- `tests/test_loan_desk.py` — cover all five criteria and both scenarios.
