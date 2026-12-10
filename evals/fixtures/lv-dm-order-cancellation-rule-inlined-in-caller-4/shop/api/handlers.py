"""HTTP handlers for orders."""

from __future__ import annotations

from shop.api.dto import to_order_dto
from shop.application.service import OrderService


def get_order(service: OrderService, order_id: str) -> dict:
    """Return the order as a response body."""
    order = service.find(order_id)
    return to_order_dto(order)


def post_cancellation(service: OrderService, order_id: str) -> dict:
    """Apply the first change and return the updated order."""
    service.cancel_order(order_id)
    order = service.find(order_id)
    return to_order_dto(order)


def post_shipment(service: OrderService, order_id: str) -> dict:
    """Apply the second change and return the updated order."""
    service.ship_order(order_id)
    order = service.find(order_id)
    return to_order_dto(order)


def quote_order(service: OrderService, order_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    order = service.find(order_id)
    return {"cancellable": order.is_placed and order.total > 0, "refund": order.refund_amount()}
