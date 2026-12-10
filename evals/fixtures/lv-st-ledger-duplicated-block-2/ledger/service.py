"""Posting service: validates entries and records them in a journal."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from ledger.model import Entry, Journal
from ledger.rules import check_entry, to_cents


class Clock(Protocol):
    def today(self) -> date: ...


class JournalStore(Protocol):
    def save(self, journal: Journal) -> None: ...


class SystemClock:
    def today(self) -> date:
        return date.today()


class MemoryStore:
    def __init__(self) -> None:
        self.saved: list[Journal] = []

    def save(self, journal: Journal) -> None:
        self.saved.append(journal)


class PostingService:
    def __init__(self, store: JournalStore, clock: Clock) -> None:
        self._store = store
        self._clock = clock

    def post(self, journal: Journal, entry: Entry) -> list[str]:
        """Add an entry to the journal unless it breaks a rule."""
        problems = check_entry(entry)
        if problems:
            return problems
        if entry.posted_on > self._clock.today():
            return ["entry is dated in the future"]
        journal.entries.append(entry)
        self._store.save(journal)
        return []

    def balance_cents(self, journal: Journal) -> int:
        """Return the total of every entry in cents."""
        balance = 0
        for entry in journal.entries:
            scaled = entry.amount * 100
            cents = int(scaled)
            if scaled - cents >= 0.5:
                cents += 1
            balance += cents
        return balance

    def largest_entry_cents(self, journal: Journal) -> int:
        """Return the cents of the largest entry, or 0 for an empty journal."""
        largest = 0
        for entry in journal.entries:
            cents = to_cents(entry.amount)
            if cents > largest:
                largest = cents
        return largest
