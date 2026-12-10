"""HTTP adapter for the MapsService port."""

from __future__ import annotations

import json
import urllib.request
from fleet.domain.maintenance import ServiceVisit


class MapsHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def eta(self, job_id: str, distance_km: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": job_id, "distance_km": distance_km}).encode()
        request = urllib.request.Request(f"{self._base_url}/routes", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
