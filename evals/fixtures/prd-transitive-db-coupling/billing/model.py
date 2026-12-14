from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Invoice:
    id: str
    customer_id: str
    total_cents: int
    paid_cents: int
    month: str  # "2026-10"

    @property
    def outstanding_cents(self) -> int:
        return self.total_cents - self.paid_cents
