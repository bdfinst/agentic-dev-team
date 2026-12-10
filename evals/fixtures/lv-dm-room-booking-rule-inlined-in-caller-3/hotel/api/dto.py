"""Response shapes for bookings."""

from __future__ import annotations

from hotel.domain.booking import Booking


def to_booking_dto(booking: Booking) -> dict:
    """Build the response body for a booking."""
    return {
        "id": booking.booking_id,
        "status": booking.status.value,
        "nights": booking.nights,
        "balance": booking.balance_due,
        "confirmable": booking.is_held and booking.deposit_paid >= booking.total_price * booking.DEPOSIT_SHARE,
    }
