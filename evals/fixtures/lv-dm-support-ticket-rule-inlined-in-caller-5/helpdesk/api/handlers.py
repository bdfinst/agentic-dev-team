"""HTTP handlers for tickets."""

from __future__ import annotations

from helpdesk.api.dto import to_ticket_dto
from helpdesk.application.service import TicketService


def get_ticket(service: TicketService, ticket_id: str) -> dict:
    """Return the ticket as a response body."""
    ticket = service.find(ticket_id)
    return to_ticket_dto(ticket)


def post_resolution(service: TicketService, ticket_id: str) -> dict:
    """Apply the first change and return the updated ticket."""
    service.resolve_ticket(ticket_id)
    ticket = service.find(ticket_id)
    return to_ticket_dto(ticket)


def post_closure(service: TicketService, ticket_id: str) -> dict:
    """Apply the second change and return the updated ticket."""
    service.close_ticket(ticket_id)
    ticket = service.find(ticket_id)
    return to_ticket_dto(ticket)


def quote_ticket(service: TicketService, ticket_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    ticket = service.find(ticket_id)
    return {"overdue": ticket.is_overdue(), "credit": max(-ticket.hours_left, 0) * ticket.CREDIT_PER_HOUR}
