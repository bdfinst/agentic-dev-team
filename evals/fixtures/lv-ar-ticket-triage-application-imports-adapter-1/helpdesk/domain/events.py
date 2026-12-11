"""Events the tickets context publishes for the escalations context."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TicketTriaged:
    ticket_id: str
    severity: float
