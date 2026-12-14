"""Claim application service: loads a claim, applies one change and saves it."""

from __future__ import annotations

from typing import Protocol

from claims.domain.claim import Claim, ClaimStatus


class ClaimRepository(Protocol):
    def get(self, claim_id: str) -> Claim: ...

    def save(self, claim: Claim) -> None: ...

    def all(self) -> list[Claim]: ...


class ClaimService:
    def __init__(self, repo: ClaimRepository) -> None:
        self._repo = repo

    def find(self, claim_id: str) -> Claim:
        """Return the claim with this id."""
        return self._repo.get(claim_id)

    def approve_claim(self, claim_id: str) -> float:
        """Apply the first change and return the amount that results."""
        claim = self._repo.get(claim_id)
        claim.approve()
        self._repo.save(claim)
        return claim.payout

    def deny_claim(self, claim_id: str) -> None:
        """Apply the second change."""
        claim = self._repo.get(claim_id)
        claim._status = ClaimStatus.DENIED
        self._repo.save(claim)

    def pending(self) -> list[Claim]:
        """Return the claims that are still in their first state."""
        return [claim for claim in self._repo.all() if claim.status is ClaimStatus.FILED]
