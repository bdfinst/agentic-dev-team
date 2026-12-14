"""HTTP adapter for the PaymentGateway port."""

from __future__ import annotations

import json
import urllib.request
from shop.domain.ordering import Order


class PaymentsHttp:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def charge(self, order_id: str, amount: float) -> bool:
        """Send the request and report whether the service accepted it."""
        body = json.dumps({"id": order_id, "amount": amount}).encode()
        request = urllib.request.Request(f"{self._base_url}/payments", data=body)
        with urllib.request.urlopen(request) as response:
            return response.status == 200
