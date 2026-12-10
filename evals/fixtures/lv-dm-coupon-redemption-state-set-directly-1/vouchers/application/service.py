"""Coupon application service: loads a coupon, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from vouchers.domain.coupon import Coupon, CouponStatus


class CouponRepository(Protocol):
    def get(self, coupon_id: str) -> Coupon: ...

    def save(self, coupon: Coupon) -> None: ...

    def all(self) -> list[Coupon]: ...


class CouponService:
    def __init__(self, repo: CouponRepository) -> None:
        self._repo = repo

    def find(self, coupon_id: str) -> Coupon:
        """Return the coupon with this id."""
        return self._repo.get(coupon_id)

    def redeem_coupon(self, coupon_id: str) -> float:
        """Apply the first change and return the amount that results."""
        coupon = self._repo.get(coupon_id)
        coupon._status = CouponStatus.REDEEMED
        self._repo.save(coupon)
        return coupon.max_discount

    def expire_coupon(self, coupon_id: str) -> None:
        """Apply the second change."""
        coupon = self._repo.get(coupon_id)
        coupon.expire()
        self._repo.save(coupon)

    def pending(self) -> list[Coupon]:
        """Return the coupons that are still in their first state."""
        return [coupon for coupon in self._repo.all() if coupon.status is CouponStatus.ACTIVE]
