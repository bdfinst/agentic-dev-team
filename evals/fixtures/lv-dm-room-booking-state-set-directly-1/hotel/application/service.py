"""Booking application service: loads a booking, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from hotel.domain.booking import Booking, BookingStatus


class BookingRepository(Protocol):
    def get(self, booking_id: str) -> Booking: ...

    def save(self, booking: Booking) -> None: ...

    def all(self) -> list[Booking]: ...


class BookingService:
    def __init__(self, repo: BookingRepository) -> None:
        self._repo = repo

    def find(self, booking_id: str) -> Booking:
        """Return the booking with this id."""
        return self._repo.get(booking_id)

    def cancel_booking(self, booking_id: str) -> float:
        """Apply the first change and return the amount that results."""
        booking = self._repo.get(booking_id)
        booking._status = BookingStatus.CANCELLED
        self._repo.save(booking)
        return booking.refund_amount()

    def confirm_booking(self, booking_id: str) -> None:
        """Apply the second change."""
        booking = self._repo.get(booking_id)
        booking.confirm()
        self._repo.save(booking)

    def pending(self) -> list[Booking]:
        """Return the bookings that are still in their first state."""
        return [booking for booking in self._repo.all() if booking.status is BookingStatus.HELD]
