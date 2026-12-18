"""HTTP handlers for coupons."""

from __future__ import annotations

from vouchers.api.dto import to_coupon_dto
from vouchers.application.service import CouponService


def get_coupon(service: CouponService, coupon_id: str) -> dict:
    """Return the coupon as a response body."""
    coupon = service.find(coupon_id)
    return to_coupon_dto(coupon)


def post_redemption(service: CouponService, coupon_id: str) -> dict:
    """Apply the first change and return the updated coupon."""
    service.redeem_coupon(coupon_id)
    coupon = service.find(coupon_id)
    return to_coupon_dto(coupon)


def post_expiry(service: CouponService, coupon_id: str) -> dict:
    """Apply the second change and return the updated coupon."""
    service.expire_coupon(coupon_id)
    coupon = service.find(coupon_id)
    return to_coupon_dto(coupon)


def quote_coupon(service: CouponService, coupon_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    coupon = service.find(coupon_id)
    return {"redeemable": coupon.is_active and coupon.remaining_value > 0 and coupon.uses_left > 0, "leftover": coupon.leftover_value()}
