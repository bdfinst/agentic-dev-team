"""Response shapes for claims."""

from __future__ import annotations

from claims.domain.claim import Claim


def to_claim_dto(claim: Claim) -> dict:
    """Build the response body for a claim."""
    return {
        "id": claim.claim_id,
        "status": claim.status.value,
        "payable": claim.payable_cost,
        "coverage": claim.payout / claim.repair_cost,
        "covered": claim.is_covered(),
    }
