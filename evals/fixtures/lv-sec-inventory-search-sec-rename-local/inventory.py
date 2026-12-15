"""Warehouse inventory lookups and stock changes over SQLite."""

from __future__ import annotations

import logging
import sqlite3
import subprocess
import traceback
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Actor:
    user_id: int
    role: str


def search_by_name(conn: sqlite3.Connection, name: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT sku, name, qty FROM items WHERE name LIKE ?", (f"%{name}%",)
    ).fetchall()


def find_by_sku(conn: sqlite3.Connection, sku: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT sku, name, qty FROM items WHERE sku = ?", (sku,)
    ).fetchone()


def list_category(conn: sqlite3.Connection, category: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT sku, name, qty FROM items WHERE category = ? ORDER BY name",
        (category,),
    ).fetchall()


def supplier_items(conn: sqlite3.Connection, supplier: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT sku, name FROM items WHERE supplier = ? AND qty > 0", (supplier,)
    ).fetchall()


def adjust_stock(
    conn: sqlite3.Connection, actor: Actor, sku: str, delta: int
) -> None:
    if actor.role != "admin":
        raise PermissionError("adjusting stock needs the admin role")
    conn.execute("UPDATE items SET qty = qty + ? WHERE sku = ?", (delta, sku))
    conn.commit()


def remove_item(conn: sqlite3.Connection, actor: Actor, sku: str) -> None:
    if actor.role != "admin":
        raise PermissionError("removing items needs the admin role")
    conn.execute("DELETE FROM items WHERE sku = ?", (sku,))
    conn.commit()


def reprice_category(
    conn: sqlite3.Connection, actor: Actor, category: str, factor: float
) -> int:
    if actor.role != "admin":
        raise PermissionError("repricing needs the admin role")
    outcome = conn.execute(
        "UPDATE items SET price = price * ? WHERE category = ?", (factor, category)
    )
    conn.commit()
    logger.info("user %s repriced %s by %s", actor.user_id, category, factor)
    return outcome.rowcount


def purge_discontinued(conn: sqlite3.Connection, actor: Actor, supplier: str) -> int:
    if actor.role != "admin":
        raise PermissionError("purging items needs the admin role")
    cur = conn.execute(
        "DELETE FROM items WHERE supplier = ? AND discontinued = 1", (supplier,)
    )
    conn.commit()
    return cur.rowcount


def print_label(printer: str, label_path: str) -> None:
    subprocess.run(["lp", "-d", printer, "--", label_path], check=True)


def low_stock_report(conn: sqlite3.Connection, threshold: int) -> dict:
    try:
        rows = conn.execute(
            "SELECT sku, qty FROM items WHERE qty < ?", (threshold,)
        ).fetchall()
    except sqlite3.Error:
        logger.error("low stock query failed\n%s", traceback.format_exc())
        return {"error": "report unavailable"}
    return {"items": [dict(row) for row in rows]}
