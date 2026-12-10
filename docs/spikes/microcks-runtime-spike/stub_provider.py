"""Stub provider for the Microcks runtime spike. Stdlib only.

Serves GET /orders/{id} and POST /orders from the fixture's contract.
Usage: python3 stub_provider.py [port]
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

DEFAULT_PORT = 18080
ORDERS_PREFIX = "/orders/"
ORDERS_PATH = "/orders"


class Handler(BaseHTTPRequestHandler):
    def _read_body(self):
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            chunks = []
            while True:
                size = int(self.rfile.readline().strip() or b"0", 16)
                if size == 0:
                    self.rfile.readline()
                    return b"".join(chunks)
                chunks.append(self.rfile.read(size))
                self.rfile.readline()
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length)

    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith(ORDERS_PREFIX):
            order_id = self.path.removeprefix(ORDERS_PREFIX)
            self._send(200, {"id": order_id, "sku": "widget", "quantity": 2})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != ORDERS_PATH:
            self._send(404, {"error": "not found"})
            return
        try:
            order = json.loads(self._read_body() or b"{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid json"})
            return
        if not isinstance(order, dict) or "sku" not in order or "quantity" not in order:
            self._send(400, {"error": "sku and quantity are required"})
            return
        self._send(
            201, {"id": "o-1", "sku": order["sku"], "quantity": order["quantity"]}
        )

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    # Binding 0.0.0.0 lets the container reach the host via host.docker.internal.
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
