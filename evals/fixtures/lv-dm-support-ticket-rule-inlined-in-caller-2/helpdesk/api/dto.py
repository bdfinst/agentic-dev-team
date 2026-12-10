"""Response shapes for tickets."""

from __future__ import annotations

from helpdesk.domain.ticket import Ticket


def to_ticket_dto(ticket: Ticket) -> dict:
    """Build the response body for a ticket."""
    return {
        "id": ticket.ticket_id,
        "status": ticket.status.value,
        "hours_left": ticket.hours_left,
        "priority": ticket.severity * ticket.customer_weight,
        "overdue": ticket.is_overdue(),
    }
