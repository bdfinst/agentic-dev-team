"""Claim aggregate: coverage rules, payouts and the decision lifecycle."""

from __future__ import annotations

from enum import Enum


class ClaimStatus(Enum):
    FILED = "filed"
    APPROVED = "approved"
    DENIED = "denied"


class Claim:
    PAYOUT_SHARE = 0.9

    def __init__(self, claim_id: str, repair_cost: float, deductible: float, within_warranty: bool) -> None:
        self._claim_id = claim_id
        if repair_cost <= 0:
            raise ValueError("repair cost must be positive")
        self._repair_cost = repair_cost
        self._deductible = deductible
        self._within_warranty = within_warranty
        self._status = ClaimStatus.FILED

    @property
    def claim_id(self) -> str:
        return self._claim_id

    @property
    def status(self) -> ClaimStatus:
        return self._status

    @property
    def repair_cost(self) -> float:
        return self._repair_cost

    @property
    def deductible(self) -> float:
        return self._deductible

    @property
    def within_warranty(self) -> bool:
        return self._within_warranty

    @property
    def is_filed(self) -> bool:
        return self._status is ClaimStatus.FILED

    @property
    def payable_cost(self) -> float:
        return self.repair_cost - self.deductible

    @property
    def payout(self) -> float:
        return self.payable_cost * self.PAYOUT_SHARE

    @property
    def coverage_ratio(self) -> float:
        return self.payout / self.repair_cost

    def is_covered(self) -> bool:
        return self.within_warranty and self.payable_cost > 0

    def customer_share(self) -> float:
        return self.repair_cost - self.payout

    def approve(self) -> None:
        if not self.is_filed:
            raise ValueError("only a filed claim can be approved")
        if not self.is_covered():
            raise ValueError("the claim is not covered by the warranty")
        self._status = ClaimStatus.APPROVED

    def deny(self) -> None:
        if not self.is_filed:
            raise ValueError("only a filed claim can be denied")
        self._status = ClaimStatus.DENIED
