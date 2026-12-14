"""Ports the gift card domain depends on."""
from __future__ import annotations

from typing import Protocol

from giftcards.model import GiftCard


class GiftCardRepository(Protocol):
    def get(self, code: str) -> GiftCard | None: ...
    def save(self, card: GiftCard) -> None: ...
