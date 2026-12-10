"""HTTP handlers for bookings."""

from __future__ import annotations

from hotel.api.dto import to_booking_dto
from hotel.application.service import BookingService


def get_booking(service: BookingService, booking_id: str) -> dict:
    """Return the booking as a response body."""
    booking = service.find(booking_id)
    return to_booking_dto(booking)


def post_cancellation(service: BookingService, booking_id: str) -> dict:
    """Apply the first change and return the updated booking."""
    service.cancel_booking(booking_id)
    booking = service.find(booking_id)
    return to_booking_dto(booking)


def post_confirmation(service: BookingService, booking_id: str) -> dict:
    """Apply the second change and return the updated booking."""
    service.confirm_booking(booking_id)
    booking = service.find(booking_id)
    return to_booking_dto(booking)


def quote_booking(service: BookingService, booking_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    booking = service.find(booking_id)
    return {"confirmable": booking.is_held and booking.deposit_paid >= booking.total_price * booking.DEPOSIT_SHARE, "refund": booking.refund_amount()}
