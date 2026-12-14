"""Booking aggregate: stay pricing, deposits and the confirmation lifecycle."""

from __future__ import annotations

from datetime import date
from enum import Enum


class BookingStatus(Enum):
    HELD = "held"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class Booking:
    DEPOSIT_SHARE = 0.3
    REFUND_SHARE = 0.5

    def __init__(
        self,
        booking_id: str,
        check_in: date,
        check_out: date,
        nightly_rate: float,
        deposit_paid: float = 0.0,
    ) -> None:
        self._booking_id = booking_id
        self._check_in = check_in
        self._check_out = check_out
        self._nightly_rate = nightly_rate
        self._deposit_paid = deposit_paid
        self._status = BookingStatus.HELD

    @property
    def booking_id(self) -> str:
        return self._booking_id

    @property
    def status(self) -> BookingStatus:
        return self._status

    @property
    def check_in(self) -> date:
        return self._check_in

    @property
    def check_out(self) -> date:
        return self._check_out

    @property
    def nightly_rate(self) -> float:
        return self._nightly_rate

    @property
    def deposit_paid(self) -> float:
        return self._deposit_paid

    @property
    def is_held(self) -> bool:
        return self._status is BookingStatus.HELD

    @property
    def nights(self) -> int:
        return (self.check_out - self.check_in).days

    @property
    def total_price(self) -> float:
        return self.nights * self.nightly_rate

    @property
    def balance_due(self) -> float:
        return self.total_price - self.deposit_paid

    def can_confirm(self) -> bool:
        return self.is_held and self.deposit_paid >= self.total_price * self.DEPOSIT_SHARE

    def refund_amount(self) -> float:
        return self.deposit_paid * self.REFUND_SHARE

    def confirm(self) -> None:
        if not self.can_confirm():
            raise ValueError("the deposit does not cover the confirmation share")
        self._status = BookingStatus.CONFIRMED

    def cancel(self) -> None:
        if self._status is BookingStatus.CANCELLED:
            raise ValueError("the booking is already cancelled")
        self._status = BookingStatus.CANCELLED
