"""Order pricing: line totals, bulk discount, shipping, tax and receipts."""

from dataclasses import dataclass
from pathlib import Path

BULK_THRESHOLD_UNITS = 10
BULK_DISCOUNT_PERCENT = 10
FREE_SHIPPING_CENTS = 5_000
SHIPPING_CENTS = 499


@dataclass(frozen=True)
class Line:
    sku: str
    unit_cents: int
    quantity: int


def line_total(line: Line) -> int:
    if line.quantity <= 0:
        raise ValueError("quantity must be positive")
    total = line.unit_cents * line.quantity
    if line.quantity >= BULK_THRESHOLD_UNITS:
        total -= total * BULK_DISCOUNT_PERCENT // 100
    return total


def subtotal(lines: list[Line]) -> int:
    return sum(line_total(line) for line in lines)


def shipping(subtotal_cents: int) -> int:
    return 0 if subtotal_cents >= FREE_SHIPPING_CENTS else SHIPPING_CENTS


def tax(subtotal_cents: int, rates, region: str) -> int:
    """Tax in cents; `rates.rate_for(region)` gives a percentage."""
    return round(subtotal_cents * rates.rate_for(region) / 100)


def order_total(lines: list[Line], rates, region: str) -> int:
    base = subtotal(lines)
    return base + shipping(base) + tax(base, rates, region)


def parse_lines(text: str) -> list[Line]:
    """Parse `sku,unit_cents,quantity` rows, one per line."""
    lines = []
    for row in text.strip().splitlines():
        sku, unit, quantity = row.split(",")
        lines.append(Line(sku, int(unit), int(quantity)))
    return lines


def receipt_line(total_cents: int, day: str) -> str:
    return f"{day} total={total_cents}"


def save_receipt(path: Path, total_cents: int) -> None:
    path.write_text(f"total={total_cents}\n")


def load_receipt(path: Path) -> int:
    return int(path.read_text().strip().removeprefix("total="))
