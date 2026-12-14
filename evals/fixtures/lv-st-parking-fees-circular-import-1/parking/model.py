"""Parking data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from parking.rules import billable_hours


@dataclass(frozen=True)
class Visit:
    plate: str
    minutes: int
    is_member: bool = False
    has_validation: bool = False


@dataclass
class Lot:
    hourly_rate: float
    daily_cap: float
    visits: list[Visit] = field(default_factory=list)
