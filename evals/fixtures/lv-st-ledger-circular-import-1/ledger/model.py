"""Ledger data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from ledger.rules import to_cents


@dataclass(frozen=True)
class Account:
    code: str
    name: str
    is_active: bool = True


@dataclass(frozen=True)
class Entry:
    account: Account
    amount: float
    posted_on: date
    memo: str = ""


@dataclass
class Journal:
    entries: list[Entry] = field(default_factory=list)
