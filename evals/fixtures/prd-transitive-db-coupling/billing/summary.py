"""Finance summary figures. Domain logic over the injected port."""
from __future__ import annotations

from billing.ports import InvoiceRepository


class SummaryService:
    def __init__(self, invoices: InvoiceRepository) -> None:
        self._invoices = invoices

    def outstanding_total(self) -> int:
        return sum(i.outstanding_cents for i in self._invoices.list_open())
