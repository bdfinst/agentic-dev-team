"""Response shapes for checkouts."""

from __future__ import annotations

from library.domain.checkout import Checkout


def to_checkout_dto(checkout: Checkout) -> dict:
    """Build the response body for a checkout."""
    return {
        "id": checkout.checkout_id,
        "status": checkout.status.value,
        "renewals_left": checkout.MAX_RENEWALS - checkout.renewals_used,
        "late_fee": checkout.late_fee,
        "renewable": checkout.can_renew(),
    }
