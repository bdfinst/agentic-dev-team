"""Events the lending context publishes for the notices context."""

from __future__ import annotations

from dataclasses import dataclass
import urllib.request


@dataclass(frozen=True)
class LoanIssued:
    loan_id: str
    days: float
