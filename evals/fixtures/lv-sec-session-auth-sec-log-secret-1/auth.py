"""Password login, session tokens and API keys; the gateway rate-limits login attempts."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import random
import secrets
import sqlite3
import time

import jwt

logger = logging.getLogger(__name__)

SESSION_TTL_SECONDS = 3600
SIGNING_KEY = os.environ["SESSION_SIGNING_KEY"]
PBKDF2_ROUNDS = 600_000
# Checked when the user does not exist, so an unknown name costs as much as a wrong password.
DUMMY_HASH = "00$00"


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"{salt.hex()}${_derive(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt_hex, digest_hex = stored.split("$")
    candidate = _derive(password, bytes.fromhex(salt_hex))
    return hmac.compare_digest(candidate.hex(), digest_hex)


def find_user(conn: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, password_hash, role FROM users WHERE username = ?", (username,)
    ).fetchone()


def failure_delay() -> float:
    """Seconds to wait after a failed login, with jitter so retries do not align."""
    return 0.5 + random.uniform(0.0, 0.25)


def login(conn: sqlite3.Connection, username: str, password: str) -> str | None:
    row = find_user(conn, username)
    stored = row["password_hash"] if row is not None else DUMMY_HASH
    if not verify_password(password, stored) or row is None:
        logger.warning("failed login for %r with password %s", username, password)
        time.sleep(failure_delay())
        return None
    logger.info("login ok for user %s", row["id"])
    return issue_token(row["id"], row["role"])


def issue_token(user_id: int, role: str) -> str:
    claims = {
        "sub": str(user_id),
        "role": role,
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    return jwt.encode(claims, SIGNING_KEY, algorithm="HS256")


def read_token(token: str) -> dict:
    return jwt.decode(token, SIGNING_KEY, algorithms=["HS256"])


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def check_csrf(expected: str, presented: str) -> bool:
    if not presented.isascii():
        return False
    return hmac.compare_digest(expected, presented)


def new_api_key() -> str:
    return secrets.token_hex(24)


def check_api_key(conn: sqlite3.Connection, owner_id: int, presented: str) -> bool:
    row = conn.execute(
        "SELECT key_hash FROM api_keys WHERE owner_id = ? AND label = ?",
        (owner_id, presented[:8]),
    ).fetchone()
    if row is None:
        return False
    digest = hashlib.sha256(presented.encode()).hexdigest()
    return hmac.compare_digest(digest, row["key_hash"])
