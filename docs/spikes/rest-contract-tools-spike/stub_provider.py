"""Stub provider for the REST contract tools spike. Stdlib only.

Serves GET /orders/{id} and POST /orders from `openapi.yaml`.
Usage: python3 stub_provider.py [port] [mode]

Modes:
  conforming    Matches the spec. Ignores unknown request fields.
  extra-field   Adds an undocumented `internalId` field to every Order.
  server-error  Fails with HTTP 500 when `quantity` is not an integer.
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

DEFAULT_PORT = 18080
DEFAULT_MODE = "conforming"
MODES = ("conforming", "extra-field", "server-error")
ORDERS_PREFIX = "/orders/"
ORDERS_PATH = "/orders"
MISSING_ID = "o-404"
QUANTITY_RANGE = range(1, 1001)


def error_body(code, message):
    return {"code": code, "message": message}


def order_body(order_id, sku, quantity, mode):
    order = {"id": order_id, "sku": sku, "quantity": quantity}
    if mode == "extra-field":
        order["internalId"] = 7
    return order


def is_integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def make_handler(mode):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload, headers=()):
            body = json.dumps(payload).encode()
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == ORDERS_PATH:
                self._method_not_allowed()
                return
            if not self.path.startswith(ORDERS_PREFIX):
                self._send(404, error_body("not_found", "No such path."))
                return
            order_id = self.path.removeprefix(ORDERS_PREFIX)
            if not order_id or order_id == MISSING_ID:
                self._send(404, error_body("not_found", f"No order {order_id}."))
                return
            self._send(200, order_body(order_id, "widget", 2, mode))

        def do_POST(self):
            if self.path.startswith(ORDERS_PREFIX):
                self._method_not_allowed()
                return
            if self.path != ORDERS_PATH:
                self._send(404, error_body("not_found", "No such path."))
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                order = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, UnicodeDecodeError):
                self._send(400, error_body("invalid_request", "Body is not JSON."))
                return
            quantity = order.get("quantity") if isinstance(order, dict) else None
            crashes = (
                mode == "server-error"
                and isinstance(order, dict)
                and "quantity" in order
                and not is_integer(quantity)
            )
            if crashes:
                self._send(500, error_body("internal", "Unhandled quantity type."))
                return
            sku = order.get("sku") if isinstance(order, dict) else None
            valid = (
                isinstance(sku, str)
                and sku != ""
                and is_integer(quantity)
                and quantity in QUANTITY_RANGE
            )
            if not valid:
                self._send(
                    400,
                    error_body(
                        "invalid_request",
                        "sku is required and quantity must be an integer from 1 to 1000.",
                    ),
                )
                return
            self._send(201, order_body("o-1", sku, quantity, mode))

        def _method_not_allowed(self):
            allowed = "POST" if self.path == ORDERS_PATH else "GET"
            self._send(
                405,
                error_body("method_not_allowed", "Method not allowed."),
                headers=(("Allow", allowed),),
            )

        def __getattr__(self, name):
            # Every other method, including ones the server does not know.
            if name.startswith("do_"):
                return self._method_not_allowed
            raise AttributeError(name)

        def log_message(self, *_args):
            pass

    return Handler


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    mode = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_MODE
    if mode not in MODES:
        sys.exit(f"unknown mode {mode!r}; use one of {', '.join(MODES)}")
    HTTPServer(("127.0.0.1", port), make_handler(mode)).serve_forever()
