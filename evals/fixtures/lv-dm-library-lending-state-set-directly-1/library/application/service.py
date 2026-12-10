"""Checkout application service: loads a checkout, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from library.domain.checkout import Checkout, CheckoutStatus


class CheckoutRepository(Protocol):
    def get(self, checkout_id: str) -> Checkout: ...

    def save(self, checkout: Checkout) -> None: ...

    def all(self) -> list[Checkout]: ...


class CheckoutService:
    def __init__(self, repo: CheckoutRepository) -> None:
        self._repo = repo

    def find(self, checkout_id: str) -> Checkout:
        """Return the checkout with this id."""
        return self._repo.get(checkout_id)

    def return_checkout(self, checkout_id: str) -> float:
        """Apply the first change and return the amount that results."""
        checkout = self._repo.get(checkout_id)
        checkout._status = CheckoutStatus.RETURNED
        self._repo.save(checkout)
        return checkout.late_fee

    def report_lost(self, checkout_id: str) -> None:
        """Apply the second change."""
        checkout = self._repo.get(checkout_id)
        checkout.declare_lost()
        self._repo.save(checkout)

    def pending(self) -> list[Checkout]:
        """Return the checkouts that are still in their first state."""
        return [checkout for checkout in self._repo.all() if checkout.status is CheckoutStatus.ON_LOAN]
