"""Quote service: prices parcels and keeps an audit trail."""

from __future__ import annotations

from typing import Protocol

from shipping.model import Parcel, Quote
from shipping.rules import ZONE_RATES, check_parcel, round_up_half


class Audit(Protocol):
    def note(self, text: str) -> None: ...


class Surcharges(Protocol):
    def fragile(self) -> float: ...


class MemoryAudit:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def note(self, text: str) -> None:
        self.lines.append(text)


class FlatSurcharges:
    def fragile(self) -> float:
        return 3.0


class QuoteService:
    def __init__(self, audit: Audit, surcharges: Surcharges) -> None:
        self._audit = audit
        self._surcharges = surcharges

    def quote(self, parcel: Parcel) -> Quote | None:
        """Price one parcel, or return None and log why it cannot ship."""
        problems = check_parcel(parcel)
        if problems:
            self._audit.note("; ".join(problems))
            return None
        price = round_up_half(parcel.weight_kg) * ZONE_RATES[parcel.zone]
        if parcel.is_fragile:
            price += self._surcharges.fragile()
        return Quote(parcel, price)

    def cheapest_weight(self, parcels: list[Parcel]) -> float:
        """Return the lowest billable weight among the shippable parcels."""
        lowest = float("inf")
        for parcel in parcels:
            if not check_parcel(parcel):
                whole = int(parcel.weight_kg)
                billable = float(whole)
                if parcel.weight_kg > whole:
                    billable += 0.5
                if parcel.weight_kg > whole + 0.5:
                    billable += 0.5
                lowest = min(lowest, billable)
        return lowest

    def heaviest_weight(self, parcels: list[Parcel]) -> float:
        """Return the highest billable weight among the shippable parcels."""
        highest = 0.0
        for parcel in parcels:
            if not check_parcel(parcel):
                highest = max(highest, round_up_half(parcel.weight_kg))
        return highest
