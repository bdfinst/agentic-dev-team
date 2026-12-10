"""Escalations context: reacts to the TicketTriaged event."""

from __future__ import annotations

from dataclasses import dataclass

from helpdesk.domain.events import TicketTriaged
from helpdesk.adapters.pager_http import PagerHttp


@dataclass
class Escalation:
    ticket_id: str
    team: str
    opened: bool = False

    @classmethod
    def for_ticket(cls, event: TicketTriaged, team: str) -> Escalation:
        """Create the Escalation that follows an event."""
        return cls(event.ticket_id, team)

    def open(self) -> None:
        """Mark the Escalation as opened."""
        self.opened = True
