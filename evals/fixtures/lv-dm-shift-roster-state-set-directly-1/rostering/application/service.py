"""Shift application service: loads a shift, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from rostering.domain.shift import Shift, ShiftStatus


class ShiftRepository(Protocol):
    def get(self, shift_id: str) -> Shift: ...

    def save(self, shift: Shift) -> None: ...

    def all(self) -> list[Shift]: ...


class ShiftService:
    def __init__(self, repo: ShiftRepository) -> None:
        self._repo = repo

    def find(self, shift_id: str) -> Shift:
        """Return the shift with this id."""
        return self._repo.get(shift_id)

    def assign_shift(self, shift_id: str) -> float:
        """Apply the first change and return the amount that results."""
        shift = self._repo.get(shift_id)
        shift._status = ShiftStatus.ASSIGNED
        self._repo.save(shift)
        return shift.pay

    def complete_shift(self, shift_id: str) -> None:
        """Apply the second change."""
        shift = self._repo.get(shift_id)
        shift.complete()
        self._repo.save(shift)

    def pending(self) -> list[Shift]:
        """Return the shifts that are still in their first state."""
        return [shift for shift in self._repo.all() if shift.status is ShiftStatus.OPEN]
