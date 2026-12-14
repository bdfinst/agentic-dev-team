"""Shipping context: reacts to the OrderPlaced event."""

from __future__ import annotations

from dataclasses import dataclass

from shop.domain.events import OrderPlaced
from shop.domain.ordering import Order


@dataclass
class Shipment:
    order_id: str
    destination: str
    dispatched: bool = False

    @classmethod
    def for_order(cls, event: OrderPlaced, destination: str) -> Shipment:
        """Create the Shipment that follows an event."""
        return cls(event.order_id, destination)

    def dispatch(self) -> None:
        """Mark the Shipment as dispatched."""
        self.dispatched = True
