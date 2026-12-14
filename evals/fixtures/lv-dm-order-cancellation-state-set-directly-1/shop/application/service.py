"""Order application service: loads a order, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from shop.domain.order import Order, OrderStatus


class OrderRepository(Protocol):
    def get(self, order_id: str) -> Order: ...

    def save(self, order: Order) -> None: ...

    def all(self) -> list[Order]: ...


class OrderService:
    def __init__(self, repo: OrderRepository) -> None:
        self._repo = repo

    def find(self, order_id: str) -> Order:
        """Return the order with this id."""
        return self._repo.get(order_id)

    def cancel_order(self, order_id: str) -> float:
        """Apply the first change and return the amount that results."""
        order = self._repo.get(order_id)
        order._status = OrderStatus.CANCELLED
        self._repo.save(order)
        return order.refund_amount()

    def ship_order(self, order_id: str) -> None:
        """Apply the second change."""
        order = self._repo.get(order_id)
        order.mark_shipped()
        self._repo.save(order)

    def pending(self) -> list[Order]:
        """Return the orders that are still in their first state."""
        return [order for order in self._repo.all() if order.status is OrderStatus.PLACED]
