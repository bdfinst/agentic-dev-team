"""Coupon aggregate: remaining value, redemption limits and the expiry lifecycle."""

from __future__ import annotations

from enum import Enum


class CouponStatus(Enum):
    ACTIVE = "active"
    REDEEMED = "redeemed"
    EXPIRED = "expired"


class Coupon:
    MAX_SHARE = 0.5

    def __init__(self, coupon_id: str, face_value: float, redeemed_value: float, uses_left: int) -> None:
        self._coupon_id = coupon_id
        if face_value <= 0:
            raise ValueError("face value must be positive")
        self._face_value = face_value
        self._redeemed_value = redeemed_value
        self._uses_left = uses_left
        self._status = CouponStatus.ACTIVE

    @property
    def coupon_id(self) -> str:
        return self._coupon_id

    @property
    def status(self) -> CouponStatus:
        return self._status

    @property
    def face_value(self) -> float:
        return self._face_value

    @property
    def redeemed_value(self) -> float:
        return self._redeemed_value

    @property
    def uses_left(self) -> int:
        return self._uses_left

    @property
    def is_active(self) -> bool:
        return self._status is CouponStatus.ACTIVE

    @property
    def remaining_value(self) -> float:
        return self.face_value - self.redeemed_value

    @property
    def max_discount(self) -> float:
        return self.remaining_value * self.MAX_SHARE

    @property
    def savings_rate(self) -> float:
        return self.max_discount / self.face_value

    def can_redeem(self) -> bool:
        return self.is_active and self.remaining_value > 0 and self.uses_left > 0

    def leftover_value(self) -> float:
        return self.remaining_value - self.max_discount

    def redeem(self) -> None:
        if not self.can_redeem():
            raise ValueError("the coupon is not active or has no value or uses left")
        self._status = CouponStatus.REDEEMED

    def expire(self) -> None:
        if not self.is_active:
            raise ValueError("only an active coupon can expire")
        self._status = CouponStatus.EXPIRED
