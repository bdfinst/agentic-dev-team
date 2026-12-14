"""SQLite adapter for the LoanStore port."""

from __future__ import annotations

import sqlite3

from library.application.issue_loan import LoanStore
from library.domain.lending import Loan
from library.domain.events import LoanIssued


class LoansSqlite(LoanStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS loans (id TEXT PRIMARY KEY, days REAL, issued INTEGER)"
        )

    def save(self, loan: Loan) -> None:
        """Insert or replace the stored loan."""
        self._connection.execute(
            "INSERT OR REPLACE INTO loans VALUES (?, ?, ?)",
            (loan.loan_id, loan.days, int(loan.issued)),
        )
        self._connection.commit()
