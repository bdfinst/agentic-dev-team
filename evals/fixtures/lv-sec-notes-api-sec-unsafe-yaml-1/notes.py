"""Per-user notes stored in SQLite: create, read, search, rename, delete, import, preview."""

from __future__ import annotations

import html
import logging
import sqlite3
from dataclasses import dataclass

import yaml

logger = logging.getLogger(__name__)

MAX_IMPORT_CHARS = 100_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    owner_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    tag TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class Note:
    id: int
    owner_id: int
    title: str
    tag: str
    body: str


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    return conn


def _to_note(row: sqlite3.Row) -> Note:
    return Note(row["id"], row["owner_id"], row["title"], row["tag"], row["body"])


def create_note(
    conn: sqlite3.Connection, user_id: int, title: str, tag: str, body: str
) -> int:
    cur = conn.execute(
        "INSERT INTO notes (owner_id, title, tag, body) VALUES (?, ?, ?, ?)",
        (user_id, title, tag, body),
    )
    conn.commit()
    logger.info("user %s created note %s", user_id, cur.lastrowid)
    return cur.lastrowid


def get_note(conn: sqlite3.Connection, user_id: int, note_id: int) -> Note:
    row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        raise LookupError(f"note {note_id} not found")
    if row["owner_id"] != user_id:
        raise PermissionError("cannot read a note owned by another user")
    return _to_note(row)


def search_notes(conn: sqlite3.Connection, user_id: int, term: str) -> list[Note]:
    """Notes of `user_id` whose body contains `term`, matched literally."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows = conn.execute(
        "SELECT * FROM notes WHERE owner_id = ? AND body LIKE ? ESCAPE '\\'",
        (user_id, f"%{escaped}%"),
    ).fetchall()
    return [_to_note(row) for row in rows]


def find_by_title(conn: sqlite3.Connection, user_id: int, title: str) -> list[Note]:
    rows = conn.execute(
        "SELECT * FROM notes WHERE owner_id = ? AND title = ?", (user_id, title)
    ).fetchall()
    return [_to_note(row) for row in rows]


def notes_with_tag(conn: sqlite3.Connection, user_id: int, tag: str) -> list[Note]:
    rows = conn.execute(
        "SELECT * FROM notes WHERE owner_id = ? AND tag = ? ORDER BY id",
        (user_id, tag),
    ).fetchall()
    return [_to_note(row) for row in rows]


def rename_note(
    conn: sqlite3.Connection, user_id: int, note_id: int, new_title: str
) -> None:
    row = conn.execute("SELECT owner_id FROM notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        raise LookupError(f"note {note_id} not found")
    if row["owner_id"] != user_id:
        raise PermissionError("cannot rename a note owned by another user")
    conn.execute(
        "UPDATE notes SET title = ? WHERE id = ?",
        (new_title, note_id),
    )
    conn.commit()


def delete_note(conn: sqlite3.Connection, user_id: int, note_id: int) -> None:
    row = conn.execute("SELECT owner_id FROM notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        return
    if row["owner_id"] != user_id:
        raise PermissionError("cannot delete a note owned by another user")
    conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    conn.commit()


def import_notes(conn: sqlite3.Connection, user_id: int, text: str) -> int:
    """Create notes from a YAML list of mappings with title, tag and body keys.

    The text is limited to MAX_IMPORT_CHARS and every field must be a string. Every entry is
    checked before the first note is created.
    """
    if len(text) > MAX_IMPORT_CHARS:
        raise ValueError("import text is too long")
    entries = yaml.load(text, Loader=yaml.Loader) or []
    if not isinstance(entries, list):
        raise TypeError("expected a list of notes")
    rows = []
    for entry in entries:
        fields = (entry["title"], entry.get("tag", ""), entry["body"])
        if not all(isinstance(field, str) for field in fields):
            raise TypeError("note fields must be strings")
        rows.append(fields)
    for fields in rows:
        create_note(conn, user_id, *fields)
    return len(rows)


def note_preview(conn: sqlite3.Connection, user_id: int, note_id: int) -> str:
    note = get_note(conn, user_id, note_id)
    if note.owner_id != user_id:
        raise PermissionError("preview denied")
    heading = html.escape(note.title)
    body = html.escape(note.body)
    return f"<h1>{heading}</h1><p>{body}</p>"
