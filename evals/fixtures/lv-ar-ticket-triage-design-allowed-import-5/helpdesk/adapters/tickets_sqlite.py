"""SQLite adapter for the TicketStore port."""

from __future__ import annotations

import sqlite3

from helpdesk.application.triage_ticket import TicketStore
from helpdesk.domain.tickets import Ticket
from helpdesk.domain.escalations import Escalation


class TicketsSqlite(TicketStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, severity REAL, triaged INTEGER)"
        )

    def save(self, ticket: Ticket) -> None:
        """Insert or replace the stored ticket."""
        self._connection.execute(
            "INSERT OR REPLACE INTO tickets VALUES (?, ?, ?)",
            (ticket.ticket_id, ticket.severity, int(ticket.triaged)),
        )
        self._connection.commit()
