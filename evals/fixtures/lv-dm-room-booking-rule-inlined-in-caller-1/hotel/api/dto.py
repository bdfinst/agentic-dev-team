"""Response shapes for bookings."""

from __future__ import annotations

from hotel.domain.booking import Booking


def to_booking_dto(booking: Booking) -> dict:
    """Build the response body for a booking."""
    return {
        "id": booking.booking_id,
        "status": booking.status.value,
        "nights": (booking.check_out - booking.check_in).days,
        "balance": booking.balance_due,
        "confirmable": booking.can_confirm(),
    }
