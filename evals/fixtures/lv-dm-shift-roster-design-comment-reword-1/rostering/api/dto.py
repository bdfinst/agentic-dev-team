"""Response shapes for shifts."""

from __future__ import annotations

from rostering.domain.shift import Shift


def to_shift_dto(shift: Shift) -> dict:
    """Assemble the response body for a shift."""
    return {
        "id": shift.shift_id,
        "status": shift.status.value,
        "duration": shift.duration_hours,
        "overtime": shift.overtime_hours,
        "assignable": shift.can_assign(),
    }
