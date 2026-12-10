"""Response shapes for orders."""

from __future__ import annotations

from shop.domain.order import Order


def to_order_dto(order: Order) -> dict:
    """Build the response body for a order."""
    return {
        "id": order.order_id,
        "status": order.status.value,
        "total": order.subtotal - order.discount_amount,
        "discount": order.discount_amount,
        "cancellable": order.can_cancel(),
    }
