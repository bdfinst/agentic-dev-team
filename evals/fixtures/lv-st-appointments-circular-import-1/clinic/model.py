"""Scheduling data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from clinic.rules import slots_needed


@dataclass(frozen=True)
class Appointment:
    patient: str
    start_minute: int
    length_minutes: int
    is_cancelled: bool = False


@dataclass
class Day:
    open_minute: int
    close_minute: int
    appointments: list[Appointment] = field(default_factory=list)
