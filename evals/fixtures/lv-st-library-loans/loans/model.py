"""Lending data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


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
