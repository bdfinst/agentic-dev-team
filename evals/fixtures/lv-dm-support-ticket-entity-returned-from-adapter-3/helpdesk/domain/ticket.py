"""Ticket aggregate: service-level timing, priority and the resolution lifecycle."""

from __future__ import annotations

from enum import Enum


class TicketStatus(Enum):
    OPEN = "open"
    RESOLVED = "resolved"
    CLOSED = "closed"


class Ticket:
    CREDIT_PER_HOUR = 5.0

    def __init__(
        self, ticket_id: str, severity: int, customer_weight: float, age_hours: float, sla_hours: float
    ) -> None:
        self._ticket_id = ticket_id
        self._severity = severity
        self._customer_weight = customer_weight
        self._age_hours = age_hours
        self._sla_hours = sla_hours
        self._status = TicketStatus.OPEN

    @property
    def ticket_id(self) -> str:
        return self._ticket_id

    @property
    def status(self) -> TicketStatus:
        return self._status

    @property
    def severity(self) -> int:
        return self._severity

    @property
    def customer_weight(self) -> float:
        return self._customer_weight

    @property
    def age_hours(self) -> float:
        return self._age_hours

    @property
    def sla_hours(self) -> float:
        return self._sla_hours

    @property
    def is_closed(self) -> bool:
        return self._status is TicketStatus.CLOSED

    @property
    def hours_left(self) -> float:
        return self.sla_hours - self.age_hours

    @property
    def priority_score(self) -> float:
        return self.severity * self.customer_weight

    def is_overdue(self) -> bool:
        return self.hours_left < 0 and not self.is_closed

    def credit_amount(self) -> float:
        return max(-self.hours_left, 0) * self.CREDIT_PER_HOUR

    def resolve(self) -> None:
        if self._status is not TicketStatus.OPEN:
            raise ValueError("only an open ticket can be resolved")
        self._status = TicketStatus.RESOLVED

    def close(self) -> None:
        if self.is_closed:
            raise ValueError("the ticket is already closed")
        self._status = TicketStatus.CLOSED
