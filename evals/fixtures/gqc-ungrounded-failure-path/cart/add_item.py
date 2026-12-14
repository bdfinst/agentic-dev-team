"""Add an item to a cart, merging the quantity when the SKU is already in it."""
from __future__ import annotations

MAX_LINE_QTY = 20


class OutOfStock(Exception):
    pass


def add_item(
    cart: dict[str, int], sku: str, qty: int, stock: dict[str, int]
) -> dict[str, int]:
    if qty < 1:
        raise ValueError("qty must be at least 1")
    merged = cart.get(sku, 0) + qty
    if merged > min(stock.get(sku, 0), MAX_LINE_QTY):
        raise OutOfStock(sku)
    return {**cart, sku: merged}
