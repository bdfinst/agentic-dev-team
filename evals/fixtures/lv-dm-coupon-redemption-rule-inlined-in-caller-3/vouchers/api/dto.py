"""Response shapes for coupons."""

from __future__ import annotations

from vouchers.domain.coupon import Coupon


def to_coupon_dto(coupon: Coupon) -> dict:
    """Build the response body for a coupon."""
    return {
        "id": coupon.coupon_id,
        "status": coupon.status.value,
        "remaining": coupon.remaining_value,
        "savings": coupon.savings_rate,
        "redeemable": coupon.is_active and coupon.remaining_value > 0 and coupon.uses_left > 0,
    }
