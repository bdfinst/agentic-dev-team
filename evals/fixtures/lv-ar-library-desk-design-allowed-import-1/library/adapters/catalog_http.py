"""HTTP adapter for the AvailabilityCheck port."""

from __future__ import annotations

import json
import urllib.request
from library.application.issue_loan import AvailabilityCheck


class CatalogHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def is_available(self, loan_id: str, days: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": loan_id, "days": days}).encode()
        request = urllib.request.Request(f"{self._base_url}/availability", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
