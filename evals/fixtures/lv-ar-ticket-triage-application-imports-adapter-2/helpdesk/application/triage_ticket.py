"""Use case: triage a ticket through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from helpdesk.domain.tickets import Ticket
from helpdesk.adapters.tickets_sqlite import TicketsSqlite


class PagerService(Protocol):
    def notify(self, ticket_id: str, severity: float) -> bool: ...


class TicketStore(Protocol):
    def save(self, ticket: Ticket) -> None: ...


class TriageTicket:
    def __init__(self, store: TicketStore, gateway: PagerService) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, ticket: Ticket) -> bool:
        """Run the use case and report whether the ticket was stored."""
        event = ticket.triage()
        if not self._gateway.notify(event.ticket_id, event.severity):
            return False
        self._store.save(ticket)
        return True
