"""A client of the orders API for the consumer tests of the contract-testing skill.

`OrdersClient` is the party under test in `references/rest/consumer-tests.md`. It
is deterministic and does no I/O of its own: every call goes through the `send`
function that the test passes in. With no defect it is the compliant client: it
sends requests that follow `fixtures/contract_testing/rest-consumer/orders.json`
and tolerates each response variant. Each other mode seeds one defect, so a test
can show that the matching check fails.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from enum import Enum
from typing import NamedTuple
from urllib.parse import quote

from contract_testing_conformance_evaluator import JSON, Request

TOLERANT = "tolerant"
OMITS_REQUIRED_FIELD = "omits-required-field"
SENDS_WRONG_TYPE = "sends-wrong-type"
CALLS_UNDEFINED_OPERATION = "calls-undefined-operation"
REJECTS_EXTRA_RESPONSE_FIELD = "rejects-extra-response-field"
REJECTS_UNKNOWN_ENUM_VALUE = "rejects-unknown-enum-value"
REQUIRES_OPTIONAL_FIELD = "requires-optional-field"
REJECTS_NULL = "rejects-null"
REJECTS_ERROR_RESPONSE = "rejects-error-response"
MODES = (
    TOLERANT,
    OMITS_REQUIRED_FIELD,
    SENDS_WRONG_TYPE,
    CALLS_UNDEFINED_OPERATION,
    REJECTS_EXTRA_RESPONSE_FIELD,
    REJECTS_UNKNOWN_ENUM_VALUE,
    REQUIRES_OPTIONAL_FIELD,
    REJECTS_NULL,
    REJECTS_ERROR_RESPONSE,
)

# The fields of `Order` in the spec fixture.
ORDER_FIELDS = ("id", "sku", "quantity", "note", "state")


class OrderStatus(Enum):
    OPEN = "open"
    SHIPPED = "shipped"


class Order(NamedTuple):
    id: str
    sku: str
    quantity: int
    note: str | None
    state: str | None


class ApiError(NamedTuple):
    """A documented error response, as the client reads it."""

    status: int
    code: str
    message: str


class OrdersClient:
    def __init__(self, send: Callable, mode: str = TOLERANT):
        self._send = send
        self._mode = mode

    def create_order(self, sku: str, quantity: int) -> Order | ApiError:
        body = {"sku": sku, "quantity": quantity}
        if self._mode == OMITS_REQUIRED_FIELD:
            del body["quantity"]
        if self._mode == SENDS_WRONG_TYPE:
            body["quantity"] = str(quantity)
        return self._call("POST", "/orders", body)

    def get_order(self, order_id: str) -> Order | ApiError:
        method = "DELETE" if self._mode == CALLS_UNDEFINED_OPERATION else "GET"
        return self._call(method, f"/orders/{quote(order_id, safe='')}", None)

    def _call(self, method: str, path: str, body: dict | None) -> Order | ApiError:
        headers = (("Accept", JSON),)
        raw = None
        if body is not None:
            headers += (("Content-Type", JSON),)
            raw = json.dumps(body)
        reply = self._send(Request(method, path, headers, raw))
        return self._read(reply.status, json.loads(reply.body))

    def _read(self, status: int, body: dict) -> Order | ApiError:
        mode = self._mode
        if not 200 <= status < 300 and mode != REJECTS_ERROR_RESPONSE:
            return ApiError(status, body["code"], body["message"])
        if mode == REJECTS_EXTRA_RESPONSE_FIELD:
            unknown = sorted(set(body) - set(ORDER_FIELDS))
            if unknown:
                raise ValueError(f"unknown field(s): {', '.join(unknown)}")
        if mode == REJECTS_NULL and None in body.values():
            raise TypeError("a field is null")
        value = body.get("state")
        if mode == REJECTS_UNKNOWN_ENUM_VALUE and value is not None:
            value = OrderStatus(value).value
        note = body["note"] if mode == REQUIRES_OPTIONAL_FIELD else body.get("note")
        return Order(body["id"], body["sku"], body["quantity"], note, value)
