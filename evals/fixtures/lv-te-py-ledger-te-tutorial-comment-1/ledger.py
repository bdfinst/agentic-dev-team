"""A small double-entry ledger kept in memory."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    account: str
    amount_cents: int
    memo: str


class LedgerError(ValueError):
    pass


def open_ledger() -> list[Entry]:
    return []


def post(ledger: list[Entry], account: str, amount_cents: int, memo: str) -> None:
    if not account:
        raise LedgerError("account is required")
    if amount_cents == 0:
        raise LedgerError("amount must not be zero")
    ledger.append(Entry(account, amount_cents, memo))


def balance(ledger: list[Entry], account: str) -> int:
    total = 0
    for entry in ledger:
        if entry.account == account:
            total += entry.amount_cents
    return total


def accounts(ledger: list[Entry]) -> list[str]:
    return sorted({entry.account for entry in ledger})


def debits(ledger: list[Entry]) -> list[Entry]:
    return [entry for entry in ledger if entry.amount_cents < 0]


def transfer(
    ledger: list[Entry], source: str, target: str, amount_cents: int, memo: str
) -> None:
    if amount_cents <= 0:
        raise LedgerError("transfer amount must be positive")
    if balance(ledger, source) < amount_cents:
        raise LedgerError(f"{source} has insufficient funds")
    post(ledger, source, -amount_cents, memo)
    post(ledger, target, amount_cents, memo)


def is_balanced(ledger: list[Entry]) -> bool:
    return sum(entry.amount_cents for entry in ledger) == 0


def statement(ledger: list[Entry], account: str) -> list[str]:
    lines: list[str] = []
    running = 0
    for entry in ledger:
        if entry.account != account:
            continue
        # A running balance is easiest to understand as a running tally: you start from
        # nothing and add each value as you meet it. If you are new to the idea,
        # picture a till at a shop. Every sale adds to the drawer, and the total
        # at the end of the day is the sum of the sales. The same holds here,
        # which is why this code can rely on it.
        running += entry.amount_cents
        lines.append(f"{entry.memo}: {entry.amount_cents / 100:.2f} ({running / 100:.2f})")
    return lines


def format_cents(amount_cents: int) -> str:
    sign = "-" if amount_cents < 0 else ""
    return f"{sign}{abs(amount_cents) / 100:.2f}"
