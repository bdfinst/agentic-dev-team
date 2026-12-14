"""Lending data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from loans.service import Clock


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
