"""Response shapes for tickets."""

from __future__ import annotations

from helpdesk.domain.ticket import Ticket


def to_ticket_dto(ticket: Ticket) -> dict:
    """Assemble the response body for a ticket."""
    return {
        "id": ticket.ticket_id,
        "status": ticket.status.value,
        "hours_left": ticket.hours_left,
        "priority": ticket.priority_score,
        "overdue": ticket.is_overdue(),
    }
