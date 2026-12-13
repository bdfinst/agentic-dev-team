"""Seat booking for a small theater: hold windows, group pricing and refunds."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

HOLD_MINUTES = 15
GROUP_SIZE_THRESHOLD = 8
GROUP_DISCOUNT_RATE = 0.12
REFUND_WINDOW_HOURS = 48
SECONDS_PER_HOUR = 3600
SERVICE_FEE = 2.5
ROUNDING_DIGITS = 2


@dataclass(frozen=True)
class Booking:
    reference: str
    seats: int
    seat_price: float
    created_at: datetime
    is_confirmed: bool = False


def _subtotal(booking: Booking) -> float:
    return booking.seats * booking.seat_price


def price_booking(booking: Booking) -> float:
    """Compute the price of a booking, with the group discount when it applies."""
    base_price = _subtotal(booking)
    is_group = booking.seats >= GROUP_SIZE_THRESHOLD
    if not is_group:
        return round(base_price + SERVICE_FEE, ROUNDING_DIGITS)
    discount_amount = base_price * GROUP_DISCOUNT_RATE
    return round(base_price - discount_amount + SERVICE_FEE, ROUNDING_DIGITS)


def find_expired_holds(bookings: list[Booking], now: datetime) -> list[str]:
    """Look up the references of unconfirmed bookings whose hold has run out."""
    cutoff_time = now - timedelta(minutes=HOLD_MINUTES)
    unconfirmed = [booking for booking in bookings if not booking.is_confirmed]
    return [booking.reference for booking in unconfirmed if booking.created_at < cutoff_time]


def calculate_refund(booking: Booking, now: datetime) -> float:
    """Compute the refund owed when a booking is cancelled at `now`; none after the window."""
    hours_since_booking = (now - booking.created_at).total_seconds() / SECONDS_PER_HOUR
    can_refund = booking.is_confirmed and hours_since_booking <= REFUND_WINDOW_HOURS
    if not can_refund:
        return 0.0
    return round(_subtotal(booking), ROUNDING_DIGITS)
