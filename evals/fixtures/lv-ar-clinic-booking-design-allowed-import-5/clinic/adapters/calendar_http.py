"""HTTP adapter for the Calendar port."""

from __future__ import annotations

import json
import urllib.request
from clinic.domain.events import AppointmentConfirmed


class CalendarHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def reserve(self, appointment_id: str, minutes: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": appointment_id, "minutes": minutes}).encode()
        request = urllib.request.Request(f"{self._base_url}/slots", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
