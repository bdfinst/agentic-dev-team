"""HTTP adapter for the CreditBureau port."""

from __future__ import annotations

import json
import urllib.request
from lending.domain.servicing import Repayment


class CreditHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def check(self, application_id: str, requested: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": application_id, "requested": requested}).encode()
        request = urllib.request.Request(f"{self._base_url}/credit-checks", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
