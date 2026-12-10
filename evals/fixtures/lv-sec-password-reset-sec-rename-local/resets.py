"""Password reset and invite flows: token issue, link signing and confirmation."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import random
import secrets
import sqlite3
import time

logger = logging.getLogger(__name__)

RESET_TTL_SECONDS = 1800
LINK_KEY = os.environ["RESET_LINK_KEY"].encode()
SMTP_PASSWORD = os.environ["SMTP_PASSWORD"]


def hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5).hex()


def new_salt() -> bytes:
    return os.urandom(16)


def new_reset_token() -> str:
    return secrets.token_urlsafe(32)


def new_invite_code() -> str:
    return secrets.token_hex(8)


def new_unlock_token() -> str:
    return secrets.token_bytes(16).hex()


def retry_after_seconds() -> int:
    """How long a client waits before asking for another reset, spread to avoid bursts."""
    return 60 + random.randint(0, 30)


def mail_credentials() -> tuple[str, str]:
    return ("noreply@example.com", SMTP_PASSWORD)


def sign_link(user_id: int, token: str) -> str:
    payload = f"{user_id}:{token}".encode()
    return hmac.new(LINK_KEY, payload, hashlib.sha256).hexdigest()


def request_reset(conn: sqlite3.Connection, email: str) -> str | None:
    row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        return None
    token = new_reset_token()
    token_digest = hashlib.sha256(token.encode()).hexdigest()
    conn.execute("DELETE FROM resets WHERE user_id = ?", (row["id"],))
    conn.execute(
        "INSERT INTO resets (user_id, token_hash, expires_at) VALUES (?, ?, ?)",
        (row["id"], token_digest, time.time() + RESET_TTL_SECONDS),
    )
    conn.commit()
    link = f"https://app.example.com/reset/{row['id']}/{token}"
    logger.info("reset requested for user %s", row["id"])
    return link


def confirm_reset(
    conn: sqlite3.Connection, user_id: int, token: str, new_password: str
) -> bool:
    row = conn.execute(
        "SELECT token_hash, expires_at FROM resets WHERE user_id = ?", (user_id,)
    ).fetchone()
    digest = hashlib.sha256(token.encode()).hexdigest()
    if row is None or row["expires_at"] < time.time():
        return False
    if not hmac.compare_digest(digest, row["token_hash"]):
        return False
    salt = new_salt()
    conn.execute(
        "UPDATE users SET password_hash = ?, salt = ? WHERE id = ?",
        (hash_password(new_password, salt), salt.hex(), user_id),
    )
    conn.execute("DELETE FROM resets WHERE user_id = ?", (user_id,))
    conn.commit()
    return True


def redeem_invite(conn: sqlite3.Connection, presented: str) -> bool:
    row = conn.execute(
        "SELECT code FROM invites WHERE used = 0 AND code = ?", (presented,)
    ).fetchone()
    if row is None or not hmac.compare_digest(row["code"], presented):
        return False
    claimed = conn.execute(
        "UPDATE invites SET used = 1 WHERE code = ? AND used = 0", (presented,)
    )
    conn.commit()
    return claimed.rowcount == 1
