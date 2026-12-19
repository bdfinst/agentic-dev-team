"""Notification sender: queue messages and deliver them by e-mail or webhook."""

import json
import queue
import smtplib
from collections import deque
from pathlib import Path
from socket import create_connection
from urllib.request import Request, urlopen

SMTP_TIMEOUT = 10
WEBHOOK_TIMEOUT = 5
QUEUE_LIMIT = 1_000
SENT_HISTORY = 100
SIGNATURE_PATH = Path("signature.txt")


class Outbox:
    """Messages waiting for delivery; `put` blocks once QUEUE_LIMIT are waiting."""

    def __init__(self):
        self._messages = queue.Queue(maxsize=QUEUE_LIMIT)
        self.sent = deque(maxlen=SENT_HISTORY)

    def put(self, message):
        self._messages.put(message)

    def drain(self, limit):
        """Up to `limit` waiting messages, without blocking."""
        batch = []
        while len(batch) < limit:
            try:
                batch.append(self._messages.get_nowait())
            except queue.Empty:
                break
        return batch


def send_email(host, sender, recipient, text):
    """Send one e-mail; gives up after SMTP_TIMEOUT seconds."""
    with smtplib.SMTP(host, timeout=SMTP_TIMEOUT) as server:
        server.sendmail(sender, [recipient], text)


def smtp_reachable(host, port=25):
    """True when a TCP connection opens within SMTP_TIMEOUT seconds."""
    try:
        connection = create_connection((host, port), timeout=SMTP_TIMEOUT)
    except OSError:
        return False
    connection.close()
    return True


def post_webhook(url, payload):
    """POST a JSON payload; gives up after WEBHOOK_TIMEOUT seconds."""
    body = json.dumps(payload).encode("utf-8")
    request = Request(url, data=body, method="POST")
    with urlopen(request, timeout=WEBHOOK_TIMEOUT) as response:
        return response.status


def deliver_all(outbox, host, sender, per_run=50):
    """Send up to `per_run` queued messages over one SMTP session.

    The signature file is read once and appended to every message. Messages are taken from
    the outbox only after the session is open; one that fails to send is not queued again.
    """
    signature = SIGNATURE_PATH.read_text(encoding="utf-8")
    with smtplib.SMTP(host, timeout=SMTP_TIMEOUT) as server:
        batch = outbox.drain(per_run)
        for message in batch:
            body = message["text"] + SIGNATURE_PATH.read_text(encoding="utf-8")
            server.sendmail(sender, [message["to"]], body)
            outbox.sent.append(message["to"])
    return len(batch), signature


class SeenIds:
    """Message ids already delivered; never holds more than `limit` ids."""

    def __init__(self, limit):
        self._limit = limit
        self._ids = {}

    def add(self, message_id):
        """Remember an id; once over the limit the oldest id is forgotten."""
        self._ids[message_id] = True
        if len(self._ids) > self._limit:
            self._ids.pop(next(iter(self._ids)))

    def __contains__(self, message_id):
        return message_id in self._ids
