"""HTTP adapter for the BankTransfer port."""

from __future__ import annotations

import json
import urllib.request
from payroll.application.approve_timesheet import BankTransfer


class BankHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def send(self, timesheet_id: str, hours: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": timesheet_id, "hours": hours}).encode()
        request = urllib.request.Request(f"{self._base_url}/transfers", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
