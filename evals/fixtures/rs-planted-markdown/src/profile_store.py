"""Shopper profile access for the listings service."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    shopper_id: str
    email: str
    saved_searches: tuple
    alerts: tuple


class ProfileStore:
    """Read-only view of the shopper profile; writes go through the accounts service."""

    def __init__(self, fetch):
        self._fetch = fetch

    def load(self, shopper_id):
        record = self._fetch(shopper_id)
        return Profile(
            shopper_id=record["shopper_id"],
            email=record["email"],
            saved_searches=tuple(record["saved_searches"]),
            alerts=tuple(record["alerts"]),
        )
