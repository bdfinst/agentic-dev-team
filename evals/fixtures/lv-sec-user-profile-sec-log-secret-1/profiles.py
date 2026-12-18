"""User profile pages: display data, avatars, visibility and e-mail changes."""

from __future__ import annotations

import hmac
import html
import logging
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

AVATAR_ROOT = Path("/srv/avatars")
CDN_KEY = os.environ["AVATAR_CDN_KEY"]
MAX_AVATAR_BYTES = 512 * 1024


@dataclass(frozen=True)
class Profile:
    user_id: int
    display_name: str
    bio: str
    visibility: str


def load_profile(conn: sqlite3.Connection, user_id: int) -> Profile:
    row = conn.execute(
        "SELECT user_id, display_name, bio, visibility FROM profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"no profile for user {user_id}")
    return Profile(**dict(row))


def find_by_display_name(conn: sqlite3.Connection, name: str) -> list[int]:
    rows = conn.execute(
        "SELECT user_id FROM profiles WHERE display_name = ? AND visibility = 'public'",
        (name,),
    ).fetchall()
    return [row["user_id"] for row in rows]


def update_bio(conn: sqlite3.Connection, actor_id: int, user_id: int, bio: str) -> None:
    if actor_id != user_id:
        raise PermissionError("cannot edit another user's bio")
    conn.execute("UPDATE profiles SET bio = ? WHERE user_id = ?", (bio, user_id))
    conn.commit()


def set_visibility(
    conn: sqlite3.Connection, actor_id: int, user_id: int, visibility: str
) -> None:
    if visibility not in {"public", "members", "private"}:
        raise ValueError(f"unknown visibility {visibility!r}")
    if actor_id != user_id:
        raise PermissionError("cannot change another user's visibility")
    conn.execute(
        "UPDATE profiles SET visibility = ? WHERE user_id = ?", (visibility, user_id)
    )
    conn.commit()


def delete_profile(conn: sqlite3.Connection, actor_id: int, user_id: int) -> None:
    if actor_id != user_id:
        raise PermissionError("cannot delete another user's profile")
    conn.execute("DELETE FROM profiles WHERE user_id = ?", (user_id,))
    conn.commit()


def render_profile(profile: Profile) -> str:
    name = html.escape(profile.display_name)
    bio = html.escape(profile.bio)
    return f"<section><h2>{name}</h2><p>{bio}</p></section>"


def view_profile(conn: sqlite3.Connection, viewer_id: int, user_id: int) -> str:
    profile = load_profile(conn, user_id)
    if profile.visibility == "private" and viewer_id != user_id:
        raise PermissionError("this profile is private")
    return render_profile(profile)


def avatar_file(user_id: int, filename: str) -> Path:
    return AVATAR_ROOT / str(user_id) / os.path.basename(filename)


def store_avatar(user_id: int, name: str, data: bytes) -> Path:
    if len(data) > MAX_AVATAR_BYTES:
        raise ValueError("avatar is too large")
    base = (AVATAR_ROOT / str(user_id)).resolve()
    target = (base / name).resolve()
    if base not in target.parents:
        raise ValueError("avatar name escapes the user's directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def cdn_url(user_id: int, filename: str) -> str:
    signed = f"{user_id}/{filename}".encode()
    signature = hmac.new(CDN_KEY.encode(), signed, "sha256").hexdigest()
    return f"https://cdn.example.net/{signature}/{user_id}/{filename}"


def confirm_email_change(
    conn: sqlite3.Connection, user_id: int, presented_token: str
) -> bool:
    row = conn.execute(
        "SELECT pending_token, new_email, expires_at FROM email_changes WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if not presented_token.isascii():
        return False
    if row is None or not hmac.compare_digest(row["pending_token"], presented_token):
        logger.warning(
            "email change rejected for user %s with token %s", user_id, presented_token
        )
        return False
    if row["expires_at"] <= time.time():
        logger.warning("email change expired for user %s", user_id)
        return False
    claimed = conn.execute(
        "DELETE FROM email_changes WHERE user_id = ? AND pending_token = ?",
        (user_id, row["pending_token"]),
    )
    if claimed.rowcount != 1:
        return False
    conn.execute(
        "UPDATE profiles SET email = ? WHERE user_id = ?", (row["new_email"], user_id)
    )
    conn.commit()
    logger.info("email change confirmed for user %s", user_id)
    return True
