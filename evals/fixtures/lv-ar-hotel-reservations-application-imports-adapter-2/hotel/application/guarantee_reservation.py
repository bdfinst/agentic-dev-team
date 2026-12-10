"""Use case: guarantee a reservation through the ports the application layer declares."""

from __future__ import annotations

from typing import Protocol

from hotel.domain.reservations import Reservation
from hotel.adapters.reservations_sqlite import ReservationsSqlite


class CardGateway(Protocol):
    def authorize(self, reservation_id: str, nights: float) -> bool: ...


class ReservationStore(Protocol):
    def save(self, reservation: Reservation) -> None: ...


class GuaranteeReservation:
    def __init__(self, store: ReservationStore, gateway: CardGateway) -> None:
        self._store = store
        self._gateway = gateway

    def execute(self, reservation: Reservation) -> bool:
        """Run the use case and report whether the reservation was stored."""
        event = reservation.guarantee()
        if not self._gateway.authorize(event.reservation_id, event.nights):
            return False
        self._store.save(reservation)
        return True
