"""Events the ordering context publishes for the shipping context."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OrderPlaced:
    order_id: str
    amount: float
