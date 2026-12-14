"""Use case: place a order through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from shop.domain.ordering import Order
from shop.adapters.payments_http import PaymentsHttp


class PaymentGateway(Protocol):
    def charge(self, order_id: str, amount: float) -> bool: ...


class OrderStore(Protocol):
    def save(self, order: Order) -> None: ...


class PlaceOrder:
    def __init__(self, store: OrderStore, gateway: PaymentGateway) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, order: Order) -> bool:
        """Run the use case and report whether the order was stored."""
        event = order.place()
        if not self._gateway.charge(event.order_id, event.amount):
            return False
        self._store.save(order)
        return True
