"""Shift aggregate: hours, overtime pay and the assignment lifecycle."""

from __future__ import annotations

from enum import Enum


class ShiftStatus(Enum):
    OPEN = "open"
    ASSIGNED = "assigned"
    COMPLETED = "completed"


class Shift:
    REGULAR_HOURS = 8
    OVERTIME_PREMIUM = 0.5

    def __init__(self, shift_id: str, start_hour: float, end_hour: float, hourly_rate: float) -> None:
        self._shift_id = shift_id
        self._start_hour = start_hour
        self._end_hour = end_hour
        self._hourly_rate = hourly_rate
        self._status = ShiftStatus.OPEN

    @property
    def shift_id(self) -> str:
        return self._shift_id

    @property
    def status(self) -> ShiftStatus:
        return self._status

    @property
    def start_hour(self) -> float:
        return self._start_hour

    @property
    def end_hour(self) -> float:
        return self._end_hour

    @property
    def hourly_rate(self) -> float:
        return self._hourly_rate

    @property
    def is_open(self) -> bool:
        return self._status is ShiftStatus.OPEN

    @property
    def duration_hours(self) -> float:
        return self.end_hour - self.start_hour

    @property
    def overtime_hours(self) -> float:
        return max(self.duration_hours - self.REGULAR_HOURS, 0)

    @property
    def pay(self) -> float:
        return self.duration_hours * self.hourly_rate + self.overtime_hours * self.hourly_rate * self.OVERTIME_PREMIUM

    def can_assign(self) -> bool:
        return self.is_open and self.duration_hours > 0

    def overtime_cost(self) -> float:
        return self.overtime_hours * self.hourly_rate * self.OVERTIME_PREMIUM

    def assign(self) -> None:
        if not self.can_assign():
            raise ValueError("only an open shift with hours can be assigned")
        self._status = ShiftStatus.ASSIGNED

    def complete(self) -> None:
        if self._status is not ShiftStatus.ASSIGNED:
            raise ValueError("only an assigned shift can be completed")
        self._status = ShiftStatus.COMPLETED
