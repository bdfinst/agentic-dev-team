"""Events the ordering context publishes for the shipping context."""

from __future__ import annotations

from dataclasses import dataclass
from shop.application.place_order import PaymentGateway


@dataclass(frozen=True)
class OrderPlaced:
    order_id: str
    amount: float
