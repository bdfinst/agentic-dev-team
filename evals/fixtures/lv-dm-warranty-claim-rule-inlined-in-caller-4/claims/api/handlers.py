"""HTTP handlers for claims."""

from __future__ import annotations

from claims.api.dto import to_claim_dto
from claims.application.service import ClaimService


def get_claim(service: ClaimService, claim_id: str) -> dict:
    """Return the claim as a response body."""
    claim = service.find(claim_id)
    return to_claim_dto(claim)


def post_approval(service: ClaimService, claim_id: str) -> dict:
    """Apply the first change and return the updated claim."""
    service.approve_claim(claim_id)
    claim = service.find(claim_id)
    return to_claim_dto(claim)


def post_denial(service: ClaimService, claim_id: str) -> dict:
    """Apply the second change and return the updated claim."""
    service.deny_claim(claim_id)
    claim = service.find(claim_id)
    return to_claim_dto(claim)


def quote_claim(service: ClaimService, claim_id: str) -> dict:
    """Return what the first change would involve, without applying it."""
    claim = service.find(claim_id)
    return {"covered": claim.within_warranty and claim.payable_cost > 0, "customer_share": claim.customer_share()}
