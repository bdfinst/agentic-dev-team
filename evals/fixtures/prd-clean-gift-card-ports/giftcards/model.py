from __future__ import annotations

from dataclasses import dataclass


@dataclass
class GiftCard:
    code: str
    balance_cents: int

    def redeem(self, amount_cents: int) -> None:
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        if amount_cents > self.balance_cents:
            raise InsufficientBalance(self.code, amount_cents, self.balance_cents)
        self.balance_cents -= amount_cents


class InsufficientBalance(Exception):
    def __init__(self, code: str, wanted: int, available: int) -> None:
        super().__init__(f"{code}: wanted {wanted}, available {available}")
        self.code, self.wanted, self.available = code, wanted, available
