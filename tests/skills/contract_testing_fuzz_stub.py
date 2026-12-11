"""A stub provider for the fuzz tests of the contract-testing skill.

`orders_provider` serves the orders API of `fixtures/contract_testing/rest-fuzz`
on `127.0.0.1` and a free port. Its mode is one of the four constants below: one
provider that follows the spec, and one for each defect that the fuzz rules in
`references/rest/fuzz-tests.md` name. The stub is the same for the reference
evaluator and for the real fuzz tool, so the two run against the same behavior.

A conforming provider answers:

- a request without the credential `VALID_CREDENTIAL`, when the provider is
  secured, with `401` and an error body;
- `POST /orders` with a body that follows `NewOrder` with `201`, and any other
  body with `400` and an error body;
- `GET /orders/{id}` with `200` for the id `KNOWN_ORDER_ID` and `404` otherwise;
- an unknown path with `404`, and a known path with another method with `405`.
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
SERVER_ERROR_ON_MALFORMED_REQUEST = "server-error-on-malformed-request"
REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM = "rejects-quantity-at-documented-maximum"
UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS = "undocumented-status-for-bad-credentials"
MODES = (
    CONFORMING,
    SERVER_ERROR_ON_MALFORMED_REQUEST,
    REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM,
    UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS,
)

CREDENTIAL_HEADER = "X-Api-Key"
VALID_CREDENTIAL = "valid-credential"
KNOWN_ORDER_ID = "o-1"

# The limits of `NewOrder` in the spec fixture.
SKU_LENGTH = (1, 20)
QUANTITY_RANGE = (1, 100)

JSON = "application/json"


class Reply(NamedTuple):
    status: int
    body: dict | None = None
    allow: str | None = None


def _error(status: int, message: str) -> Reply:
    return Reply(status, {"message": message})


def _is_valid_new_order(body: object) -> bool:
    if not isinstance(body, dict):
        return False
    sku, quantity = body.get("sku"), body.get("quantity")
    return (
        isinstance(sku, str)
        and SKU_LENGTH[0] <= len(sku) <= SKU_LENGTH[1]
        and isinstance(quantity, int)
        and not isinstance(quantity, bool)
        and QUANTITY_RANGE[0] <= quantity <= QUANTITY_RANGE[1]
    )


def _create_order(mode: str, raw_body: bytes) -> Reply:
    try:
        body = json.loads(raw_body)
    except ValueError:
        body = None
    if not _is_valid_new_order(body):
        status = 500 if mode == SERVER_ERROR_ON_MALFORMED_REQUEST else 400
        return _error(status, "invalid order")
    if mode == REJECTS_QUANTITY_AT_DOCUMENTED_MAXIMUM and (
        body["quantity"] == QUANTITY_RANGE[1]
    ):
        return _error(400, "invalid order")
    return Reply(201, {"id": "o-2", "sku": body["sku"], "quantity": body["quantity"]})


def _get_order(order_id: str) -> Reply:
    if order_id == KNOWN_ORDER_ID:
        return Reply(200, {"id": KNOWN_ORDER_ID, "sku": "widget", "quantity": 2})
    return _error(404, "no order")


def _missing_credentials(mode: str) -> Reply:
    status = 403 if mode == UNDOCUMENTED_STATUS_FOR_BAD_CREDENTIALS else 401
    return _error(status, "missing or invalid credentials")


def answer(
    mode: str,
    secured: bool,
    method: str,
    path: str,
    credential: str | None,
    body: bytes,
) -> Reply:
    segments = [unquote(part) for part in path.strip("/").split("/")]
    if segments == ["orders"]:
        allowed = "POST"
    elif len(segments) == 2 and segments[0] == "orders":
        allowed = "GET"
    else:
        return _error(404, "no such path")
    if method != allowed:
        return Reply(405, {"message": "method not allowed"}, allow=allowed)
    if secured and credential != VALID_CREDENTIAL:
        return _missing_credentials(mode)
    if method == "POST":
        return _create_order(mode, body)
    return _get_order(segments[1])


class Provider:
    """The running stub: its base URL, and each request it received."""

    def __init__(self, base_url: str, received: list[tuple[str, str]]) -> None:
        self.base_url = base_url
        self.received = received


@contextmanager
def orders_provider(mode: str, *, secured: bool = True) -> Iterator[Provider]:
    assert mode in MODES, mode
    received: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _serve(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            path = urlsplit(self.path).path
            received.append((self.command, path))
            reply = answer(
                mode,
                secured,
                self.command,
                path,
                self.headers.get(CREDENTIAL_HEADER),
                body,
            )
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
            # Answer every method, so that an unlisted one such as TRACE or
            # QUERY gets a 405 and not a server-side 501.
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
    """A function that sends one `Request` to `base_url` and returns the status."""

    def send(request) -> int:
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
            response.read()
            return response.status
        finally:
            connection.close()

    return send
