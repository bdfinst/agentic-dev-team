"""Stock levels for a small warehouse: reservations, restocking and reports."""

REORDER_POINT = 20
RESTOCK_BATCH = 50
MAX_STOCK = 500


def reserve(stock, sku, quantity):
    """Remove `quantity` units of `sku` from `stock` and return the new level.

    Raises ValueError when quantity is not positive, or when fewer than
    `quantity` units are on hand. Taking exactly what is on hand is allowed
    and leaves zero.
    """
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    on_hand = stock.get(sku, 0)
    if on_hand < quantity:
        raise ValueError(f"only {on_hand} of {sku} on hand")
    stock[sku] = on_hand - quantity
    return stock[sku]


def restock(stock, sku, quantity):
    """Add `quantity` units of `sku` and return the new level.

    The level is capped at MAX_STOCK; units that do not fit are discarded.
    Raises ValueError when quantity is not positive.
    """
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    level = stock.get(sku, 0) + quantity
    stock[sku] = min(level, MAX_STOCK)
    return stock[sku]


def needs_reorder(stock, sku):
    """True when the level of `sku` is below the reorder point.

    A level equal to the reorder point does not need a reorder.
    """
    return stock.get(sku, 0) < REORDER_POINT


def reorder_list(stock):
    """SKUs that need a reorder, in the order they appear in `stock`."""
    sku_list = []
    for sku in stock:
        if needs_reorder(stock, sku):
            sku_list.append(sku)
    return sku_list


def restock_plan(stock):
    """Units to order per SKU that needs a reorder.

    Each such SKU gets one RESTOCK_BATCH, and a second batch when its level is
    zero.
    """
    plan = {}
    for sku in reorder_list(stock):
        batches = 1
        if stock.get(sku, 0) == 0:
            batches = 2
        plan[sku] = batches * RESTOCK_BATCH
    return plan


def total_units(stock):
    """Sum of every level in `stock`."""
    total = 0
    for level in stock.values():
        total += level
    return total


def audit_line(sku, expected, counted):
    """One audit row; a count that differs from the expected one is flagged MISMATCH."""
    status = "ok"
    if counted != expected:
        status = "MISMATCH"
    return f"{sku}: expected {expected}, counted {counted} [{status}]"
