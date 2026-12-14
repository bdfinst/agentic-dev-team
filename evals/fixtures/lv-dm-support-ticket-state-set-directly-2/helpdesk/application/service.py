"""Ticket application service: loads a ticket, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from helpdesk.domain.ticket import Ticket, TicketStatus


class TicketRepository(Protocol):
    def get(self, ticket_id: str) -> Ticket: ...

    def save(self, ticket: Ticket) -> None: ...

    def all(self) -> list[Ticket]: ...


class TicketService:
    def __init__(self, repo: TicketRepository) -> None:
        self._repo = repo

    def find(self, ticket_id: str) -> Ticket:
        """Return the ticket with this id."""
        return self._repo.get(ticket_id)

    def resolve_ticket(self, ticket_id: str) -> float:
        """Apply the first change and return the amount that results."""
        ticket = self._repo.get(ticket_id)
        ticket.resolve()
        self._repo.save(ticket)
        return ticket.credit_amount()

    def close_ticket(self, ticket_id: str) -> None:
        """Apply the second change."""
        ticket = self._repo.get(ticket_id)
        ticket._status = TicketStatus.CLOSED
        self._repo.save(ticket)

    def pending(self) -> list[Ticket]:
        """Return the tickets that are still in their first state."""
        return [ticket for ticket in self._repo.all() if ticket.status is TicketStatus.OPEN]
