"""Export orders as CSV for the finance team's spreadsheet.

Written during an autonomous /build run (commit "build: finance export").
"""

import csv
import io

# ADR-0023: the column order is part of the contract with finance, whose import
# macro reads columns by position. Reordering silently shifts every amount.
EXPORT_COLUMNS = ("order_id", "placed_on", "customer", "amount_cents", "currency")


def row_for(order: dict) -> list[str]:
    return [str(order[column]) for column in EXPORT_COLUMNS]


def to_csv(orders: list[dict]) -> str:
    buffer = io.StringIO()
    # ADR-0023: CRLF line endings, because the finance import macro splits rows on them.
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(EXPORT_COLUMNS)
    for order in orders:
        writer.writerow(row_for(order))
    return buffer.getvalue()


def to_bytes(orders: list[dict]) -> bytes:
    # ADR-0023: utf-8-sig writes the byte order mark, without which the
    # spreadsheet shows customer names with accents as mojibake.
    return to_csv(orders).encode("utf-8-sig")


def guard_formula(cell: str) -> str:
    # Rule CX1: a cell that starts with = + - or @ gets a leading quote, so the
    # spreadsheet never runs it as a formula.
    return "'" + cell if cell[:1] in ("=", "+", "-", "@") else cell


def page_size() -> int:
    # Rule CX2: the spreadsheet import stops at 50000 rows, so exports are paged at that size.
    return 50000


def amount_text(amount_cents: int) -> str:
    # Rule CX3: amounts keep 2 decimals and use a dot, whatever the locale of the host.
    return f"{amount_cents // 100}.{amount_cents % 100:02d}"
