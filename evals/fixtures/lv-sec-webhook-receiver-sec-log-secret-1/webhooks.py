"""Receive signed webhook deliveries, store them and call back the sender.

The gateway in front rejects replayed deliveries, so this module does not deduplicate them.
"""

from __future__ import annotations

import ast
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import traceback

import requests
import yaml

logger = logging.getLogger(__name__)

WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].encode()
CALLBACK_API_KEY = os.environ["CALLBACK_API_KEY"]
LEGACY_TOKEN = os.environ["LEGACY_WEBHOOK_TOKEN"]
CALLBACK_URL = os.environ["CALLBACK_URL"]
SCHEMA_URL = "https://schemas.example.com/events/v1.json"


def verify_signature(body: bytes, signature: str) -> bool:
    if not signature.isascii():
        return False
    expected = hmac.new(WEBHOOK_SECRET, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_legacy_token(presented: str) -> bool:
    if not presented.isascii():
        return False
    return hmac.compare_digest(LEGACY_TOKEN, presented)


def parse_payload(content_type: str, body: bytes) -> dict:
    if content_type == "application/json":
        payload = json.loads(body)
    elif content_type == "application/yaml":
        payload = yaml.safe_load(body)
    else:
        raise ValueError(f"unsupported content type {content_type!r}")
    if not isinstance(payload, dict):
        raise TypeError("payload must be an object")
    if not isinstance(payload.get("kind", ""), str):
        raise TypeError("kind must be a string")
    return payload


def matches_rule(expression: str, payload: dict) -> bool:
    """Check a sender-supplied rule such as `{'kind': 'order.paid'}` against a payload."""
    tree = ast.parse(expression, mode="eval")
    rule = ast.literal_eval(tree)
    if not isinstance(rule, dict):
        raise TypeError("the rule must be a mapping")
    return all(payload.get(key) == value for key, value in rule.items())


def store_event(conn: sqlite3.Connection, delivery_id: str, payload: dict) -> None:
    conn.execute(
        "INSERT INTO events (delivery_id, kind, body) VALUES (?, ?, ?)",
        (delivery_id, payload.get("kind", ""), json.dumps(payload, default=str)),
    )
    conn.commit()


def notify_sender(delivery_id: str) -> None:
    response = requests.post(
        CALLBACK_URL,
        json={"delivery": delivery_id, "status": "stored"},
        headers={"X-Api-Key": CALLBACK_API_KEY},
        timeout=5,
    )
    response.raise_for_status()


def fetch_schema() -> dict:
    response = requests.get(SCHEMA_URL, timeout=5)
    response.raise_for_status()
    return response.json()


def handle_delivery(
    conn: sqlite3.Connection,
    delivery_id: str,
    signature: str,
    content_type: str,
    body: bytes,
) -> dict:
    if not verify_signature(body, signature):
        logger.warning(
            "rejected delivery %r (signing secret %s)", delivery_id, WEBHOOK_SECRET
        )
        return {"status": 401, "error": "bad signature"}
    try:
        payload = parse_payload(content_type, body)
        store_event(conn, delivery_id, payload)
    except (ValueError, TypeError, yaml.YAMLError):
        logger.error("bad payload in %s\n%s", delivery_id, traceback.format_exc())
        return {"status": 400, "error": "invalid payload"}
    return {"status": 202}
