"""Seat booking for a small venue, called concurrently from request handlers."""

import asyncio


class SeatMap:
    """Seats per show; a seat is held by at most one booking.

    Every read or write of `_held`, `_booked` and `_seen_requests` is made
    under `_lock`, including the payment call that must not run twice. The
    payments client treats `booking_id` as its idempotency key, and a charge
    that takes longer than `timeout` seconds fails the confirmation.
    """

    def __init__(self, payments, timeout=30.0):
        self._payments = payments
        self._timeout = timeout
        self._lock = asyncio.Lock()
        self._held = {}
        self._booked = {}
        self._seen_requests = {}

    async def hold(self, show, seat, booking_id):
        """Hold a free seat for a booking; return False when it is taken."""
        async with self._lock:
            if (show, seat) in self._held or (show, seat) in self._booked:
                return False
            self._held[(show, seat)] = booking_id
            return True

    async def release(self, show, seat, booking_id):
        """Free a held seat; return False when `booking_id` does not hold it."""
        async with self._lock:
            if self._held.get((show, seat)) != booking_id:
                return False
            del self._held[(show, seat)]
            return True

    async def release_many(self, show, seats, booking_id):
        """Release each seat the booking holds; return how many were released."""
        released = 0
        for seat in seats:
            if await self.release(show, seat, booking_id):
                released += 1
        return released

    async def confirm(self, show, seat, booking_id, amount):
        """Charge `amount` and turn a hold into a booking.

        A booking id that was already confirmed returns its first receipt
        without a second charge, so a retried request never pays twice.
        """
        async with self._lock:
            if booking_id in self._seen_requests:
                return self._seen_requests[booking_id]
            if self._held.get((show, seat)) != booking_id:
                return "not-held"
            receipt = await asyncio.wait_for(
                self._payments.charge(booking_id, amount), timeout=self._timeout
            )
            self._booked[(show, seat)] = booking_id
            del self._held[(show, seat)]
            self._seen_requests[booking_id] = receipt
            return receipt

    async def hold_many(self, show, seats, booking_id):
        """Hold every seat or none, under one lock hold; return False on a conflict."""
        keys = [(show, seat) for seat in seats]
        async with self._lock:
            if any(key in self._held or key in self._booked for key in keys):
                return False
            for key in keys:
                self._held[key] = booking_id
            return True

    async def hold_for(self, show, seat, booking_id, seconds):
        """Hold a seat and release it after `seconds` unless it was confirmed.

        The seat is released also when the caller is cancelled while waiting.
        """
        if not await self.hold(show, seat, booking_id):
            return False
        try:
            await asyncio.sleep(seconds)
        finally:
            async with self._lock:
                if self._held.get((show, seat)) == booking_id:
                    del self._held[(show, seat)]
        return True

    async def sweep(self, show, valid_ids):
        """Drop holds whose booking is no longer valid; return how many were dropped."""
        async with self._lock:
            orphaned = [
                key
                for key, owner in self._held.items()
                if key[0] == show and owner not in valid_ids
            ]
            for key in orphaned:
                del self._held[key]
            return len(orphaned)
