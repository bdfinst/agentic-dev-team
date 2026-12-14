"""Fee service: prices visits and tracks the day's takings."""

from __future__ import annotations

from typing import Protocol

from parking.model import Lot, Visit
from parking.rules import billable_hours, check_visit


class Ledger(Protocol):
    def add(self, plate: str, fee: float) -> None: ...


class Gate(Protocol):
    def open(self, plate: str) -> None: ...


class MemoryLedger:
    def __init__(self) -> None:
        self.rows: list[tuple[str, float]] = []

    def add(self, plate: str, fee: float) -> None:
        self.rows.append((plate, fee))


class BarrierGate:
    def open(self, plate: str) -> None:
        print(f"barrier up for {plate}")


class FeeService:
    def __init__(self, ledger: Ledger, gate: Gate) -> None:
        self._ledger = ledger
        self._gate = gate

    def checkout(self, lot: Lot, visit: Visit) -> float:
        """Charge a visit, record the fee and open the gate."""
        if check_visit(visit):
            return 0.0
        fee = 0.0
        if not (visit.is_member or visit.has_validation):
            fee = min(billable_hours(visit.minutes) * lot.hourly_rate, lot.daily_cap)
        self._ledger.add(visit.plate, fee)
        self._gate.open(visit.plate)
        return fee

    def longest_stay_hours(self, lot: Lot) -> int:
        """Return the billable hours of the longest valid visit."""
        longest = 0
        for visit in lot.visits:
            if not check_visit(visit):
                hours = billable_hours(visit.minutes)
                longest = max(longest, hours)
        return longest

    def average_hours(self, lot: Lot) -> float:
        """Return the mean billable hours over the valid visits."""
        total = 0
        valid = 0
        for visit in lot.visits:
            if not check_visit(visit):
                hours = visit.minutes // 60
                if visit.minutes % 60 > 10:
                    hours += 1
                total += max(hours, 1)
                valid += 1
        return total / valid if valid else 0.0
