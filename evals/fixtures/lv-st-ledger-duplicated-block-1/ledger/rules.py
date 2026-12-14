"""Entry rules for the ledger: rounding, validation and period totals."""

from __future__ import annotations

from datetime import date

from ledger.model import Entry, Journal


def to_cents(amount: float) -> int:
    """Convert a currency amount to whole cents, rounding half up."""
    scaled = amount * 100
    cents = int(scaled)
    if scaled - cents >= 0.5:
        cents += 1
    return cents


def check_entry(entry: Entry) -> list[str]:
    """Return the reasons an entry cannot be posted; empty when it can."""
    problems = []
    if not entry.account.is_active:
        problems.append(f"account {entry.account.code} is closed")
    if entry.amount == 0:
        problems.append("amount is zero")
    return problems


def total_for_period(journal: Journal, code: str, start: date, end: date) -> int:
    """Sum the cents posted to one account within a period."""
    total = 0
    for entry in journal.entries:
        if entry.account.code != code:
            continue
        if entry.posted_on < start:
            continue
        if entry.posted_on > end:
            continue
        scaled = entry.amount * 100
        cents = int(scaled)
        if scaled - cents >= 0.5:
            cents += 1
        total += cents
    return total


def count_ready(journal: Journal, today: date) -> int:
    """Count the entries that are active, dated and valid as of `today`."""
    ready = 0
    for entry in journal.entries:
        if not entry.account.is_active:
            continue
        if entry.posted_on > today:
            continue
        if not check_entry(entry):
            ready += 1
    return ready
