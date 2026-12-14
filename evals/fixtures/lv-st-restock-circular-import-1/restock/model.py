"""Inventory data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from restock.rules import cases_needed


@dataclass(frozen=True)
class Item:
    sku: str
    on_hand: int
    reorder_point: int
    target_level: int
    case_size: int
    is_discontinued: bool = False


@dataclass
class Warehouse:
    items: list[Item] = field(default_factory=list)
