"""Late-fee rules for overdue equipment-rental invoices."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

GRACE_PERIOD_DAYS = 3
DAILY_FEE_RATE = 0.015
MAX_FEE_FRACTION = 0.25
REMINDER_INTERVAL_DAYS = 7
ROUNDING_DIGITS = 2


@dataclass(frozen=True)
class Invoice:
    number: str
    customer: str
    amount_due: float
    due_date: date
    is_settled: bool = False


def _days_late(invoice: Invoice, today: date) -> int:
    return (today - invoice.due_date).days


def calculate_late_fee(invoice: Invoice, today: date) -> float:
    """Work out the fee owed once an invoice is past its grace period."""
    days_late = _days_late(invoice, today)
    is_late = days_late > GRACE_PERIOD_DAYS
    if not is_late:
        return 0.0
    daily_fee = invoice.amount_due * DAILY_FEE_RATE
    fee_cap = invoice.amount_due * MAX_FEE_FRACTION
    return round(min(daily_fee * days_late, fee_cap), ROUNDING_DIGITS)


def summarize_overdue(invoices: list[Invoice], today: date) -> dict[str, float]:
    """Return the count and total amount of unpaid invoices that are overdue."""
    unpaid_invoices = [invoice for invoice in invoices if not invoice.is_settled]
    overdue = [invoice for invoice in unpaid_invoices if _days_late(invoice, today) > 0]
    total_amount = sum(invoice.amount_due for invoice in overdue)
    return {"count": len(overdue), "total": round(total_amount, ROUNDING_DIGITS)}


def build_reminder(invoice: Invoice, today: date) -> str | None:
    """Build the reminder text, or None when no reminder is due today."""
    days_late = _days_late(invoice, today)
    has_open_balance = invoice.amount_due > 0 and not invoice.is_settled
    if not has_open_balance:
        return None
    if days_late <= 0 or days_late % REMINDER_INTERVAL_DAYS != 0:
        return None
    customer_name = invoice.customer.title()
    return f"{customer_name}: invoice {invoice.number} is {days_late} days late."
