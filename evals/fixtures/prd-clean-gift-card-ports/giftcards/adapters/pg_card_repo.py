"""Postgres adapter for GiftCardRepository."""
from __future__ import annotations

import psycopg
from giftcards.model import GiftCard


class PgGiftCardRepository:
    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    def get(self, code: str) -> GiftCard | None:
        row = self._conn.execute(
            "SELECT code, balance_cents FROM gift_cards WHERE code = %s", (code,)
        ).fetchone()
        return GiftCard(*row) if row else None

    def save(self, card: GiftCard) -> None:
        self._conn.execute(
            "UPDATE gift_cards SET balance_cents = %s WHERE code = %s",
            (card.balance_cents, card.code),
        )
