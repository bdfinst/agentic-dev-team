"""Redeem loyalty points against an order total; one point is worth one cent."""
from __future__ import annotations

MINIMUM_REDEMPTION = 100


class InsufficientPoints(Exception):
    pass


def redeem(balance: int, points: int, order_total_cents: int) -> tuple[int, int]:
    """Return (new_balance, discount_cents)."""
    if points < MINIMUM_REDEMPTION:
        raise ValueError("below the minimum redemption")
    if points > balance:
        raise InsufficientPoints(points)
    discount = min(points, order_total_cents)
    return balance - discount, discount
