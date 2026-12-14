"""Ordering context: the order and the rule for place it."""

from __future__ import annotations

from dataclasses import dataclass

from shop.domain.events import OrderPlaced
from shop.application.place_order import PaymentGateway


@dataclass
class Order:
    order_id: str
    amount: float
    placed: bool = False

    def place(self) -> OrderPlaced:
        """Mark the order as placed and return the event that announces it."""
        if self.amount <= 0:
            raise ValueError("an order needs a positive amount")
        self.placed = True
        return OrderPlaced(self.order_id, self.amount)
