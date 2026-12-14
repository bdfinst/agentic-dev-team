"""Restock service: plans and values purchase orders for a warehouse."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from restock.model import Warehouse
from restock.rules import cases_needed, check_item


class Clock(Protocol):
    def today(self) -> date: ...


class OrderLog(Protocol):
    def record(self, sku: str, cases: int, placed_on: date) -> None: ...


class SystemClock:
    def today(self) -> date:
        return date.today()


class MemoryLog:
    def __init__(self) -> None:
        self.rows: list[tuple[str, int, date]] = []

    def record(self, sku: str, cases: int, placed_on: date) -> None:
        self.rows.append((sku, cases, placed_on))


class RestockService:
    def __init__(self, log: OrderLog, clock: Clock) -> None:
        self._log = log
        self._clock = clock

    def plan_order(self, warehouse: Warehouse) -> dict[str, int]:
        """Return the cases to order for each SKU that needs restocking."""
        order = {}
        for item in warehouse.items:
            if item.on_hand < item.reorder_point and not check_item(item):
                cases = (item.target_level - item.on_hand) // item.case_size
                if (item.target_level - item.on_hand) % item.case_size:
                    cases += 1
                order[item.sku] = cases
        return order

    def place_order(self, warehouse: Warehouse) -> int:
        """Log every planned line and return how many lines were placed."""
        order = self.plan_order(warehouse)
        for sku, cases in order.items():
            self._log.record(sku, cases, self._clock.today())
        return len(order)

    def order_value(self, warehouse: Warehouse, case_cost: float) -> float:
        """Return the cost of the cases needed to refill the shortfalls."""
        value = 0.0
        for item in warehouse.items:
            shortfall = item.target_level - item.on_hand
            if shortfall > 0 and not check_item(item):
                value += cases_needed(shortfall, item.case_size) * case_cost
        return value
