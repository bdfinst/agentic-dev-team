"""Month-bucket queries shared by the finance CSV export and the dashboards."""
from __future__ import annotations

import psycopg
from billing.settings import DATABASE_URL


def monthly_totals(month: str) -> tuple[int, int]:
    """Return (billed_cents, paid_cents) for `month` ("2026-10")."""
    with psycopg.connect(DATABASE_URL) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(total_cents), 0), COALESCE(SUM(paid_cents), 0) "
            "FROM invoices WHERE month = %s",
            (month,),
        ).fetchone()
    return row[0], row[1]
