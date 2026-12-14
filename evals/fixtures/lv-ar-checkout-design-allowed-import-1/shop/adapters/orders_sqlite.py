"""SQLite adapter for the OrderStore port."""

from __future__ import annotations

import sqlite3

from shop.application.place_order import OrderStore
from shop.domain.ordering import Order
from shop.domain.events import OrderPlaced


class OrdersSqlite(OrderStore):
    def __init__(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, amount REAL, placed INTEGER)"
        )

    def save(self, order: Order) -> None:
        """Insert or replace the stored order."""
        self._connection.execute(
            "INSERT OR REPLACE INTO orders VALUES (?, ?, ?)",
            (order.order_id, order.amount, int(order.placed)),
        )
        self._connection.commit()
