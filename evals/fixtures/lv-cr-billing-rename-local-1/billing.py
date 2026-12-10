"""Invoice totals: line items, volume discounts, late fees and receipts."""

GRACE_DAYS = 5
LATE_FEE_RATE = 0.02
LATE_FEE_CAP = 50.00
BULK_THRESHOLD = 10
BULK_DISCOUNT = 0.10


def line_total(unit_price, quantity):
    """Price of one invoice line: unit_price * quantity.

    A line of more than 10 units gets 10% off; a line of exactly 10 units pays
    full price. Raises ValueError when unit_price is negative or quantity is
    not positive.
    """
    if unit_price < 0:
        raise ValueError("unit_price must not be negative")
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    amount = unit_price * quantity
    if quantity > BULK_THRESHOLD:
        amount = amount * (1 - BULK_DISCOUNT)
    return round(amount, 2)


def invoice_total(lines):
    """Sum of line_total over (unit_price, quantity) pairs; 0.0 for no lines."""
    amount = 0.0
    for unit_price, quantity in lines:
        amount += line_total(unit_price, quantity)
    return round(amount, 2)


def late_fee(balance, days_overdue):
    """Fee for an overdue balance.

    No fee up to and including the 5-day grace period. After that the fee is
    2% of the balance, never more than 50.00. Raises ValueError when
    days_overdue is negative.
    """
    if days_overdue < 0:
        raise ValueError("days_overdue must not be negative")
    if days_overdue <= GRACE_DAYS:
        return 0.0
    fee = min(balance * LATE_FEE_RATE, LATE_FEE_CAP)
    return round(fee, 2)


def receipt_line(name, quantity, amount):
    """One receipt row such as 'Widget x3: 29.97'."""
    return f"{name} x{quantity}: {amount:.2f}"


def overdue_notice(customer, days_overdue):
    """Reminder text naming the customer and the days overdue.

    An account that is not overdue (days_overdue is 0) gets an empty string.
    """
    if days_overdue == 0:
        return ""
    return f"Dear {customer}, your account is {days_overdue} days overdue."
