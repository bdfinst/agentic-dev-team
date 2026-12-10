"""Tickets context: the ticket and the rule for triage it."""

from __future__ import annotations

from dataclasses import dataclass

from helpdesk.domain.events import TicketTriaged
from helpdesk.domain.escalations import Escalation


@dataclass
class Ticket:
    ticket_id: str
    severity: float
    triaged: bool = False

    def triage(self) -> TicketTriaged:
        """Mark the ticket as triaged and return the event that announces it."""
        if self.severity <= 0:
            raise ValueError("a ticket needs a positive severity")
        self.triaged = True
        return TicketTriaged(self.ticket_id, self.severity)
