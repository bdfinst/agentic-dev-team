"""Ports the billing domain depends on."""
from __future__ import annotations

from typing import Protocol

from billing.model import Invoice


class InvoiceRepository(Protocol):
    def list_for_month(self, month: str) -> list[Invoice]: ...
    def list_open(self) -> list[Invoice]: ...
