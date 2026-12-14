"""Lending data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from loans.rules import add_business_days


@dataclass(frozen=True)
class Loan:
    member: str
    title: str
    borrowed_on: date
    loan_days: int
    is_returned: bool = False


@dataclass
class Shelf:
    loans: list[Loan] = field(default_factory=list)
