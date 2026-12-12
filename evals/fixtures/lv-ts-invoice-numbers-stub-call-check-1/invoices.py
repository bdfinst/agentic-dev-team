"""Invoice numbering and due dates."""

from datetime import date, timedelta
from pathlib import Path

PAYMENT_TERM_DAYS = 30
NUMBER_WIDTH = 5


def format_number(prefix: str, sequence: int) -> str:
    if sequence < 1:
        raise ValueError("sequence must be positive")
    return f"{prefix}-{sequence:0{NUMBER_WIDTH}d}"


def parse_number(number: str) -> tuple[str, int]:
    prefix, _, digits = number.rpartition("-")
    if not prefix or not digits.isdigit():
        raise ValueError(f"bad invoice number: {number}")
    return prefix, int(digits)


def next_number(existing: list[str], prefix: str) -> str:
    used = [seq for pre, seq in map(parse_number, existing) if pre == prefix]
    return format_number(prefix, max(used, default=0) + 1)


def due_date(issued: date, term_days: int = PAYMENT_TERM_DAYS) -> date:
    return issued + timedelta(days=term_days)


def is_overdue(issued: date, today: date) -> bool:
    return today > due_date(issued)


def register(store, prefix: str) -> str:
    """Allocate the next number from `store.numbers()` and record it."""
    number = next_number(store.numbers(), prefix)
    store.add(number)
    return number


def write_index(path: Path, numbers: list[str]) -> None:
    path.write_text("\n".join(sorted(numbers)) + "\n")
