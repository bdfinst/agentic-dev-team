"""Reorder rules: case rounding, validation and warehouse totals."""

from __future__ import annotations

from restock.model import Item, Warehouse


def cases_needed(units: int, case_size: int) -> int:
    """Return how many whole cases cover a number of units."""
    cases = units // case_size
    if units % case_size:
        cases += 1
    return cases


def has_case_size(item: Item) -> bool:
    """Return whether the item has a positive case size."""
    return item.case_size > 0


def check_item(item: Item) -> list[str]:
    """Return the reasons an item cannot be reordered; empty when it can."""
    problems = []
    if item.is_discontinued:
        problems.append(f"{item.sku} is discontinued")
    if not has_case_size(item):
        problems.append(f"{item.sku} has no case size")
    return problems


def total_cases_to_order(warehouse: Warehouse) -> int:
    """Sum the cases needed by every orderable item with a case size that is below its reorder point."""
    total = 0
    for item in warehouse.items:
        if item.is_discontinued:
            continue
        if item.on_hand >= item.reorder_point:
            continue
        if not has_case_size(item):
            continue
        cases = (item.target_level - item.on_hand) // item.case_size
        if (item.target_level - item.on_hand) % item.case_size:
            cases += 1
        total += cases
    return total


def count_low_stock(warehouse: Warehouse) -> int:
    """Count the orderable items that are below their reorder point."""
    count = 0
    for item in warehouse.items:
        if item.is_discontinued:
            continue
        if not has_case_size(item):
            continue
        if item.on_hand < item.reorder_point:
            count += 1
    return count
