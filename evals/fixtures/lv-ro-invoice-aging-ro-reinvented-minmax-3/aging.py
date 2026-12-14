"""Accounts-receivable aging: bucket open invoices by how late they are and total each bucket."""

from dataclasses import dataclass
from datetime import date

GRACE_DAYS = 5
BUCKET_LIMITS = (30, 60, 90)
WRITE_OFF_DAYS = 180
MINIMUM_REMINDER_CENTS = 1000


@dataclass(frozen=True)
class Invoice:
    number: str
    customer: str
    amount_cents: int
    paid_cents: int
    due: date
    disputed: bool = False


def balance_cents(invoice: Invoice) -> int:
    return invoice.amount_cents - invoice.paid_cents


def days_late(invoice: Invoice, today: date) -> int:
    return (today - invoice.due).days


def is_collectible(invoice: Invoice, today: date) -> bool:
    return balance_cents(invoice) > 0 and not invoice.disputed and days_late(invoice, today) > GRACE_DAYS


def needs_reminder(invoice: Invoice, today: date) -> bool:
    return is_collectible(invoice, today) and balance_cents(invoice) >= MINIMUM_REMINDER_CENTS


def customer_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def bucket_label(late_days: int) -> str:
    for limit in BUCKET_LIMITS:
        if late_days <= limit:
            return f"1-{limit}" if limit == BUCKET_LIMITS[0] else f"up to {limit}"
    return f"over {BUCKET_LIMITS[-1]}"


def open_balance_cents(invoices: list[Invoice]) -> int:
    return sum(balance_cents(invoice) for invoice in invoices)


def disputed_cents(invoices: list[Invoice]) -> int:
    return sum(balance_cents(i) for i in invoices if i.disputed)


def latest_due(invoices: list[Invoice]) -> date:
    return max(invoice.due for invoice in invoices)


def earliest_due(invoices: list[Invoice]) -> date:
    return min(invoice.due for invoice in invoices)


def largest_balance_cents(invoices: list[Invoice]) -> int:
    largest = balance_cents(invoices[0])
    for invoice in invoices:
        if balance_cents(invoice) > largest:
            largest = balance_cents(invoice)
    return largest


def any_disputed(invoices: list[Invoice]) -> bool:
    return any(invoice.disputed for invoice in invoices)


def all_settled(invoices: list[Invoice]) -> bool:
    return all(balance_cents(invoice) == 0 for invoice in invoices)


def collectible(invoices: list[Invoice], today: date) -> list[Invoice]:
    return [inv for inv in invoices if is_collectible(inv, today)]


def reminders(invoices: list[Invoice], today: date) -> list[str]:
    return [i.number for i in invoices if needs_reminder(i, today)]


def aging_report(invoices: list[Invoice], today: date) -> dict[str, int]:
    report: dict[str, int] = {}
    for invoice in collectible(invoices, today):
        label = bucket_label(days_late(invoice, today))
        report[label] = report.get(label, 0) + balance_cents(invoice)
    return report


def write_off_candidates(invoices: list[Invoice], today: date) -> list[str]:
    return [
        invoice.number
        for invoice in invoices
        if is_collectible(invoice, today) and days_late(invoice, today) > WRITE_OFF_DAYS
    ]


def totals_by_customer(invoices: list[Invoice]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for invoice in invoices:
        key = customer_key(invoice.customer)
        totals[key] = totals.get(key, 0) + balance_cents(invoice)
    return totals


def same_customer(first: Invoice, second: Invoice) -> bool:
    return customer_key(first.customer) == customer_key(second.customer)


def statement_line(invoice: Invoice, today: date) -> str:
    balance = balance_cents(invoice) / 100
    return f"{invoice.number} {customer_key(invoice.customer)} {balance:.2f} late {days_late(invoice, today)}d"
