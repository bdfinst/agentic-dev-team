"""Events the tickets context publishes for the escalations context."""

from __future__ import annotations

from dataclasses import dataclass
from helpdesk.application.triage_ticket import PagerService


@dataclass(frozen=True)
class TicketTriaged:
    ticket_id: str
    severity: float
