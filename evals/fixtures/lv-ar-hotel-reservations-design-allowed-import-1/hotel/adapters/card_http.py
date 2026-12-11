"""HTTP adapter for the CardGateway port."""

from __future__ import annotations

import json
import urllib.request
from hotel.application.guarantee_reservation import CardGateway


class CardHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def authorize(self, reservation_id: str, nights: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": reservation_id, "nights": nights}).encode()
        request = urllib.request.Request(f"{self._base_url}/authorizations", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
