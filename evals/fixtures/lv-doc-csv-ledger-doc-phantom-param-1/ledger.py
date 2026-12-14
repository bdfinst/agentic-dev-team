"""Read a CSV ledger of dated amounts and summarise it."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass(frozen=True)
class Entry:
    """One ledger row.

    Attributes:
        day (date): The booking date.
        category (str): Free-form label such as "rent".
        amount (Decimal): Positive for income, negative for spending.
    """

    day: date
    category: str
    amount: Decimal


def parse_amount(text: str) -> Decimal:
    """Parse a money string such as "1,234.50" or "(40.00)".

    Args:
        text (str): The cell text. Parentheses mean a negative amount.

    Returns:
        Decimal: The amount, negative when the text is wrapped in parentheses.

    Raises:
        ValueError: If the text is not a number.
    """
    cleaned = text.strip().replace(",", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    if negative:
        cleaned = cleaned[1:-1]
    try:
        value = Decimal(cleaned)
    except InvalidOperation as error:
        raise ValueError(f"not a number: {text!r}") from error
    return -value if negative else value


def parse_row(row: dict[str, str]) -> Entry:
    """Convert one CSV row into an entry.

    Args:
        row (dict): A mapping with the keys "date", "category" and "amount".

    Returns:
        Entry: The parsed entry.

    Raises:
        ValueError: If the date or the amount cannot be parsed.
    """
    return Entry(
        day=date.fromisoformat(row["date"]),
        category=row["category"].strip().lower(),
        amount=parse_amount(row["amount"]),
    )


def load_ledger(path: Path, delimiter: str = ",") -> list[Entry]:
    """Read every row of a CSV file.

    Args:
        path (Path): The file to read. The first line must be a header.
        delimiter (str): The column separator. Defaults to ",".

    Returns:
        list[Entry]: The entries sorted by date, oldest first.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If a row cannot be parsed.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        entries = [
            parse_row(row) for row in csv.DictReader(handle, delimiter=delimiter)
        ]
    # sort by date only; rows on the same day keep file order
    return sorted(entries, key=lambda entry: entry.day)


def balance(entries: list[Entry]) -> Decimal:
    """Add up all amounts.

    Args:
        entries (list): The entries to total.

    Returns:
        Decimal: The sum, zero for an empty list.
    """
    return sum((entry.amount for entry in entries), Decimal(0))


def monthly_totals(entries: list[Entry]) -> dict[str, Decimal]:
    """Group amounts by calendar month.

    Args:
        entries (list): The entries to group.
        year (int): Only include this calendar year. Defaults to None.

    Returns:
        dict: Month keys such as "2026-03" mapped to the month's net amount.
    """
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for entry in entries:
        totals[entry.day.strftime("%Y-%m")] += entry.amount
    return dict(totals)


def by_category(entries: list[Entry], category: str) -> list[Entry]:
    """Pick the entries that have a category.

    Args:
        entries (list): The entries to filter.
        category (str): The label to match, ignoring case.

    Returns:
        list[Entry]: The matching entries in their original order.
    """
    wanted = category.strip().lower()
    return [entry for entry in entries if entry.category == wanted]


def largest_expense(entries: list[Entry]) -> Entry | None:
    """Find the entry with the most negative amount.

    Args:
        entries (list): The entries to search.

    Returns:
        Entry | None: The biggest expense, or None when nothing was spent.
    """
    expenses = [entry for entry in entries if entry.amount < 0]
    return min(expenses, key=lambda entry: entry.amount, default=None)
