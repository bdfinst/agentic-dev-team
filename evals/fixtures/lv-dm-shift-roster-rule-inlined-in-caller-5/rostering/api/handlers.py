"""HTTP handlers for shifts."""

from __future__ import annotations

from rostering.api.dto import to_shift_dto
from rostering.application.service import ShiftService


def get_shift(service: ShiftService, shift_id: str) -> dict:
    """Return the shift as a response body."""
    shift = service.find(shift_id)
    return to_shift_dto(shift)


def post_assignment(service: ShiftService, shift_id: str) -> dict:
    """Apply the first change and return the updated shift."""
    service.assign_shift(shift_id)
    shift = service.find(shift_id)
    return to_shift_dto(shift)


def post_completion(service: ShiftService, shift_id: str) -> dict:
    """Apply the second change and return the updated shift."""
    service.complete_shift(shift_id)
    shift = service.find(shift_id)
    return to_shift_dto(shift)


def quote_shift(service: ShiftService, shift_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    shift = service.find(shift_id)
    return {"assignable": shift.can_assign(), "overtime_cost": shift.overtime_hours * shift.hourly_rate * shift.OVERTIME_PREMIUM}
