"""Order aggregate: lines, totals and the cancellation lifecycle."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class OrderStatus(Enum):
    PLACED = "placed"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Line:
    sku: str
    quantity: int
    unit_price: float


class Order:
    CANCELLATION_FEE_RATE = 0.1

    def __init__(self, order_id: str, lines: list[Line], discount_rate: float = 0.0) -> None:
        self._order_id = order_id
        self._lines = list(lines)
        self._discount_rate = discount_rate
        self._status = OrderStatus.PLACED

    @property
    def order_id(self) -> str:
        return self._order_id

    @property
    def status(self) -> OrderStatus:
        return self._status

    @property
    def discount_rate(self) -> float:
        return self._discount_rate

    @property
    def is_placed(self) -> bool:
        return self._status is OrderStatus.PLACED

    @property
    def subtotal(self) -> float:
        return sum(line.quantity * line.unit_price for line in self._lines)

    @property
    def discount_amount(self) -> float:
        return self.subtotal * self.discount_rate

    @property
    def total(self) -> float:
        return self.subtotal - self.discount_amount

    def can_cancel(self) -> bool:
        return self.is_placed and self.total > 0

    def cancellation_fee(self) -> float:
        return self.total * self.CANCELLATION_FEE_RATE

    def refund_amount(self) -> float:
        return self.total - self.cancellation_fee()

    def cancel(self) -> None:
        if not self.can_cancel():
            raise ValueError("only a placed, non-empty order can be cancelled")
        self._status = OrderStatus.CANCELLED

    def mark_shipped(self) -> None:
        if not self.is_placed:
            raise ValueError("only a placed order can ship")
        self._status = OrderStatus.SHIPPED
