"""HTTP adapter for the PagerService port."""

from __future__ import annotations

import json
import urllib.request
from helpdesk.application.triage_ticket import PagerService


class PagerHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def notify(self, ticket_id: str, severity: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": ticket_id, "severity": severity}).encode()
        request = urllib.request.Request(f"{self._base_url}/pages", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
