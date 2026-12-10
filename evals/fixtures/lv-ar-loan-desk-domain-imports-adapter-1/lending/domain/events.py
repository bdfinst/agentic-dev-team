"""Events the underwriting context publishes for the servicing context."""

from __future__ import annotations

from dataclasses import dataclass
from lending.adapters.applications_sqlite import ApplicationsSqlite


@dataclass(frozen=True)
class LoanDecided:
    application_id: str
    requested: float
