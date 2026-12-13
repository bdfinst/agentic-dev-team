"""Checkout aggregate: renewals, late fees and the return lifecycle."""

from __future__ import annotations

from enum import Enum


class CheckoutStatus(Enum):
    ON_LOAN = "on_loan"
    RETURNED = "returned"
    LOST = "lost"


class Checkout:
    FEE_PER_DAY = 0.25
    MAX_RENEWALS = 2
    REPLACEMENT_MARKUP = 1.5

    def __init__(
        self,
        checkout_id: str,
        book_price: float,
        days_late: int,
        renewals_used: int,
        has_reservation: bool,
    ) -> None:
        self._checkout_id = checkout_id
        self._book_price = book_price
        self._days_late = days_late
        self._renewals_used = renewals_used
        self._has_reservation = has_reservation
        self._status = CheckoutStatus.ON_LOAN

    @property
    def checkout_id(self) -> str:
        return self._checkout_id

    @property
    def status(self) -> CheckoutStatus:
        return self._status

    @property
    def book_price(self) -> float:
        return self._book_price

    @property
    def days_late(self) -> int:
        return self._days_late

    @property
    def renewals_used(self) -> int:
        return self._renewals_used

    @property
    def has_reservation(self) -> bool:
        return self._has_reservation

    @property
    def is_on_loan(self) -> bool:
        return self._status is CheckoutStatus.ON_LOAN

    @property
    def renewals_left(self) -> int:
        return self.MAX_RENEWALS - self.renewals_used

    @property
    def late_fee(self) -> float:
        return self.days_late * self.FEE_PER_DAY

    def can_renew(self) -> bool:
        return self.is_on_loan and self.renewals_left > 0 and not self.has_reservation

    def loss_charge(self) -> float:
        return self.book_price * self.REPLACEMENT_MARKUP + self.late_fee

    def return_book(self) -> None:
        if not self.is_on_loan:
            raise ValueError("only a book on loan can be returned")
        self._status = CheckoutStatus.RETURNED

    def declare_lost(self) -> None:
        if not self.is_on_loan:
            raise ValueError("only a book on loan can be lost")
        self._status = CheckoutStatus.LOST
