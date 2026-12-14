"""Redeem a gift card at checkout. Domain logic over the injected port."""
from __future__ import annotations

from giftcards.model import GiftCard
from giftcards.ports import GiftCardRepository


class UnknownCard(Exception):
    pass


class RedemptionService:
    def __init__(self, cards: GiftCardRepository) -> None:
        self._cards = cards

    def redeem(self, code: str, amount_cents: int) -> GiftCard:
        card = self._cards.get(code)
        if card is None:
            raise UnknownCard(code)
        card.redeem(amount_cents)
        self._cards.save(card)
        return card
