"""A stub provider for the conformance tests of the contract-testing skill.

`orders_provider` serves the orders API of `fixtures/contract_testing/rest-conformance`
on `127.0.0.1` and a free port. Its mode is one of the constants below: one
provider that follows the spec, and one for each defect that the conformance rules
in `references/rest/provider-tests.md` name. The stub is the same for the reference
evaluator and for the real conformance tool, so the two run against the same behavior.

A conforming provider answers:

- `POST /orders` with a body that follows `NewOrder` with `201` and an `Order`,
  and ignores a field that `NewOrder` does not name;
- `POST /orders` with any other body with `400` and an `Error`;
- `GET /orders/{id}` with `200` and an `Order` for every id except `MISSING_ORDER_ID`,
  and with `404` and an `Error` for that one;
- another path with `404`, and a known path with another method with `405`.
"""

from __future__ import annotations

import http.client
import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

CONFORMING = "conforming"
UNDOCUMENTED_FIELD = "undocumented-field"
WRONG_STATUS = "wrong-status"
WRONG_ERROR_SHAPE = "wrong-error-shape"
REJECTS_EXTRA_FIELD = "rejects-extra-field"
MODES = (
    CONFORMING,
    UNDOCUMENTED_FIELD,
    WRONG_STATUS,
    WRONG_ERROR_SHAPE,
    REJECTS_EXTRA_FIELD,
)

MISSING_ORDER_ID = "o-404"
UNDOCUMENTED_FIELD_NAME = "internalId"
# The fields of `NewOrder` in the spec fixture.
NEW_ORDER_FIELDS = ("sku", "quantity")
QUANTITY_RANGE = (1, 1000)

JSON = "application/json"


class Reply(NamedTuple):
    status: int
    body: dict | None = None
    allow: str | None = None


class Response(NamedTuple):
    """What a sender returns: the status and the body text of one answer."""

    status: int
    body: str


def _error(mode: str, status: int, code: str, message: str) -> Reply:
    if mode == WRONG_ERROR_SHAPE:
        return Reply(status, {"error": message})
    return Reply(status, {"code": code, "message": message})


def _order(mode: str, order_id: str, sku: str, quantity: int) -> dict:
    order = {"id": order_id, "sku": sku, "quantity": quantity}
    if mode == UNDOCUMENTED_FIELD:
        order[UNDOCUMENTED_FIELD_NAME] = 7
    return order


def _is_valid_new_order(body: object) -> bool:
    if not isinstance(body, dict):
        return False
    sku, quantity = body.get("sku"), body.get("quantity")
    return (
        isinstance(sku, str)
        and sku != ""
        and isinstance(quantity, int)
        and not isinstance(quantity, bool)
        and QUANTITY_RANGE[0] <= quantity <= QUANTITY_RANGE[1]
    )


def _create_order(mode: str, raw_body: bytes) -> Reply:
    try:
        body = json.loads(raw_body)
    except ValueError:
        body = None
    invalid = _error(mode, 400, "invalid_request", "invalid order")
    if not _is_valid_new_order(body):
        return invalid
    if mode == REJECTS_EXTRA_FIELD and set(body) - set(NEW_ORDER_FIELDS):
        return invalid
    status = 200 if mode == WRONG_STATUS else 201
    return Reply(status, _order(mode, "o-2", body["sku"], body["quantity"]))


def _get_order(mode: str, order_id: str) -> Reply:
    if order_id == MISSING_ORDER_ID:
        return _error(mode, 404, "not_found", f"No order {order_id}.")
    return Reply(200, _order(mode, order_id, "widget", 2))


def answer(mode: str, method: str, path: str, body: bytes) -> Reply:
    segments = [unquote(part) for part in path.strip("/").split("/")]
    if segments == ["orders"]:
        allowed = "POST"
    elif len(segments) == 2 and segments[0] == "orders":
        allowed = "GET"
    else:
        return _error(mode, 404, "not_found", "No such path.")
    if method != allowed:
        return Reply(405, {"message": "method not allowed"}, allow=allowed)
    if method == "POST":
        return _create_order(mode, body)
    return _get_order(mode, segments[1])


class Provider:
    """The running stub: its base URL, and each request it received."""

    def __init__(self, base_url: str, received: list[tuple[str, str]]) -> None:
        self.base_url = base_url
        self.received = received


@contextmanager
def orders_provider(mode: str) -> Iterator[Provider]:
    assert mode in MODES, mode
    received: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _serve(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            path = urlsplit(self.path).path
            received.append((self.command, path))
            reply = answer(mode, self.command, path, body)
            payload = json.dumps(reply.body).encode() if reply.body else b""
            self.send_response(reply.status)
            if reply.body:
                self.send_header("Content-Type", JSON)
            self.send_header("Content-Length", str(len(payload)))
            if reply.allow:
                self.send_header("Allow", reply.allow)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        def __getattr__(self, name: str):
            # Answer every method, so that an unlisted one gets a 405 and not a
            # server-side 501.
            if name.startswith("do_"):
                return self._serve
            raise AttributeError(name)

        def log_message(self, *_args) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        yield Provider(f"http://{host}:{port}", received)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)


def sender(base_url: str) -> Callable:
    """A function that sends one `Request` to `base_url` and returns the `Response`."""

    def send(request) -> Response:
        parts = urlsplit(base_url)
        connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=10)
        try:
            connection.request(
                request.method,
                request.path,
                body=request.body.encode() if request.body is not None else None,
                headers=dict(request.headers),
            )
            response = connection.getresponse()
            return Response(response.status, response.read().decode("utf-8", "replace"))
        finally:
            connection.close()

    return send
