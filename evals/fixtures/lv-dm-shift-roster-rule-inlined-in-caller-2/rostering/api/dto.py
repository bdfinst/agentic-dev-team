"""Response shapes for shifts."""

from __future__ import annotations

from rostering.domain.shift import Shift


def to_shift_dto(shift: Shift) -> dict:
    """Build the response body for a shift."""
    return {
        "id": shift.shift_id,
        "status": shift.status.value,
        "duration": shift.duration_hours,
        "overtime": max(shift.duration_hours - shift.REGULAR_HOURS, 0),
        "assignable": shift.can_assign(),
    }
