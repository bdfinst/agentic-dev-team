"""HTTP handlers for checkouts."""

from __future__ import annotations

from library.api.dto import to_checkout_dto
from library.application.service import CheckoutService


def get_checkout(service: CheckoutService, checkout_id: str) -> dict:
    """Return the checkout as a response body."""
    checkout = service.find(checkout_id)
    return to_checkout_dto(checkout)


def post_return(service: CheckoutService, checkout_id: str) -> dict:
    """Apply the first change and return the updated checkout."""
    service.return_checkout(checkout_id)
    checkout = service.find(checkout_id)
    return to_checkout_dto(checkout)


def post_loss(service: CheckoutService, checkout_id: str) -> dict:
    """Apply the second change and return the updated checkout."""
    service.report_lost(checkout_id)
    checkout = service.find(checkout_id)
    return to_checkout_dto(checkout)


def quote_checkout(service: CheckoutService, checkout_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    checkout = service.find(checkout_id)
    return {"renewable": checkout.is_on_loan and checkout.renewals_left > 0 and not checkout.has_reservation, "loss_charge": checkout.loss_charge()}
