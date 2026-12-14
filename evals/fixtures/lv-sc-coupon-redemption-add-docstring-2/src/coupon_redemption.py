from dataclasses import dataclass, replace
from datetime import date

VALID_DAYS = 30
MAX_REDEMPTIONS = 100
MAX_PERCENT = 50
MIN_ORDER_CENTS = 1000


class CouponError(Exception):
    pass


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: int
    issued_on: date
    redemptions: int = 0


def issue_coupon(code, percent, issued_on):
    if percent > MAX_PERCENT:
        raise CouponError("discount too high")
    return Coupon(code, percent, issued_on)


def redeem(coupon, order_cents, today):
    """Redeem."""
    if (today - coupon.issued_on).days > VALID_DAYS:
        raise CouponError("expired")
    if coupon.redemptions >= MAX_REDEMPTIONS:
        raise CouponError("exhausted")
    if order_cents < MIN_ORDER_CENTS:
        raise CouponError("order too small")
    discount = order_cents * coupon.percent // 100
    return discount, replace(coupon, redemptions=coupon.redemptions + 1)


def remaining_uses(coupon):
    return MAX_REDEMPTIONS - coupon.redemptions
