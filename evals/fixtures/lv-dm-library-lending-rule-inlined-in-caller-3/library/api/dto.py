"""Response shapes for checkouts."""

from __future__ import annotations

from library.domain.checkout import Checkout


def to_checkout_dto(checkout: Checkout) -> dict:
    """Build the response body for a checkout."""
    return {
        "id": checkout.checkout_id,
        "status": checkout.status.value,
        "renewals_left": checkout.renewals_left,
        "late_fee": checkout.late_fee,
        "renewable": checkout.is_on_loan and checkout.renewals_left > 0 and not checkout.has_reservation,
    }
