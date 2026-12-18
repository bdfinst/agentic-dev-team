"""Time-limited download links for the files in a user's storage area."""

from __future__ import annotations

import hmac
import html
import logging
import os
import random
import secrets
import sqlite3
import time
import traceback
from pathlib import Path

logger = logging.getLogger(__name__)

STORAGE_ROOT = Path("/srv/storage")
LINK_TTL_SECONDS = 86400
LINK_SECRET = os.environ["LINK_SIGNING_SECRET"].encode()
MIRRORS = ("https://files-a.example.net", "https://files-b.example.net")


def user_dir(user_id: int) -> Path:
    return STORAGE_ROOT / str(user_id)


def resolve_file(user_id: int, name: str) -> Path:
    base = user_dir(user_id).resolve()
    path = (base / name).resolve()
    if base not in path.parents:
        raise ValueError("file name escapes the user's storage area")
    return path


def save_upload(user_id: int, filename: str, data: bytes) -> Path:
    clean = os.path.basename(filename)
    target = user_dir(user_id) / clean
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def upload_id() -> str:
    return secrets.token_hex(8)


def archive_path(user_id: int, archive_name: str) -> Path:
    if archive_name != os.path.basename(archive_name):
        raise ValueError("archive name must be a plain file name")
    return user_dir(user_id) / "archives" / archive_name


def list_files(user_id: int) -> str:
    names = sorted(p.name for p in user_dir(user_id).iterdir() if p.is_file())
    items = "".join(f"<li>{html.escape(name)}</li>" for name in names)
    return f"<ul>{items}</ul>"


def page_title(user_id: int) -> str:
    return f"<title>{html.escape(user_dir(user_id).name)}</title>"


def sign_link(token: str) -> str:
    return hmac.new(LINK_SECRET, token.encode(), "sha256").hexdigest()


def check_signature(token: str, signature: str) -> bool:
    if not signature.isascii():
        return False
    return hmac.compare_digest(sign_link(token), signature)


def create_link(conn: sqlite3.Connection, user_id: int, name: str) -> str:
    path = resolve_file(user_id, name)
    if not path.is_file():
        raise FileNotFoundError(name)
    token = secrets.token_urlsafe(24)
    conn.execute(
        "INSERT INTO links (token, owner_id, path, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, str(path), time.time() + LINK_TTL_SECONDS),
    )
    conn.commit()
    return token


def open_link(conn: sqlite3.Connection, token: str) -> Path:
    row = conn.execute(
        "SELECT path, expires_at FROM links WHERE token = ?", (token,)
    ).fetchone()
    if row is None or row["expires_at"] < time.time():
        raise LookupError("link expired or unknown")
    return Path(row["path"])


def revoke_link(conn: sqlite3.Connection, user_id: int, token: str) -> None:
    row = conn.execute(
        "SELECT owner_id FROM links WHERE token = ?", (token,)
    ).fetchone()
    if row is None:
        return
    if row["owner_id"] != user_id:
        raise PermissionError("cannot revoke a link owned by another user")
    conn.execute("DELETE FROM links WHERE token = ?", (token,))
    conn.commit()


def extend_link(conn: sqlite3.Connection, user_id: int, token: str, hours: int) -> None:
    row = conn.execute(
        "SELECT owner_id FROM links WHERE token = ?", (token,)
    ).fetchone()
    if row is None:
        raise LookupError("unknown link")
    if row["owner_id"] != user_id:
        raise PermissionError("cannot extend a link owned by another user")
    conn.execute(
        "UPDATE links SET expires_at = expires_at + ? WHERE token = ?",
        (hours * 3600, token),
    )
    conn.commit()


def link_usage(conn: sqlite3.Connection, user_id: int, token: str) -> int:
    row = conn.execute(
        "SELECT owner_id, downloads FROM links WHERE token = ?", (token,)
    ).fetchone()
    if row is None:
        raise LookupError("unknown link")
    if row["owner_id"] != user_id:
        raise PermissionError("cannot read usage of a link owned by another user")
    return row["downloads"]


def pick_mirror() -> str:
    return random.choice(MIRRORS)


def download_failed(name: str) -> dict:
    logger.error("download of %r failed\n%s", name, traceback.format_exc())
    return {"error": "download failed"}
