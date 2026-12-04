#!/usr/bin/env python3
"""Compare working-tree snapshots taken before and after panel dispatch.

A snapshot holds, for each path `git status --porcelain=v1 -z
--untracked-files=all --renames` lists, its status code and a hash of its
content: the SHA-256 of a file, `deleted` when the path is gone, `symlink:`
plus the SHA-256 of the link's target text (a link is not followed),
`directory` for anything else that is not a regular file (a nested
repository's content is not compared), `unreadable:` plus the size and
modification time when the file cannot be read, and bare `unreadable` when
the path cannot be inspected at all. A staged
rename is one entry under the new path, with the old path under `from`.
Ignored paths are not listed, so they are not compared. A path is reported
when its status, hash, or rename source differs between the two snapshots, so a file that was
already modified and changes again is reported, and a change undone during the
review is not. A path that is not valid UTF-8 refuses the snapshot, so no two
paths share one key.

The `compare` command writes `worktree.json` through `workdir.py` with the changed paths
under `changed`, except those under `.claude/agent-memory/`, which go under
`agent_memory`. Nothing is reverted.

Git runs with an argument list and no shell, so no path or spec text reaches a
shell.

Usage:
    worktree_diff.py snapshot --out FILE [--repo DIR]
    worktree_diff.py compare --before FILE --after FILE --work-dir D

A refusal prints one line to stderr and exits 2.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import workdir

AGENT_MEMORY_PREFIX = ".claude/agent-memory/"
DELETED = "deleted"
DIRECTORY = "directory"
UNREADABLE = "unreadable"
SYMLINK_PREFIX = "symlink:"
_READ_CHUNK = 1 << 20
_ENTRY_KEYS = {"status", "hash", "from"}
_DRIVE_RE = re.compile(r"[A-Za-z]:")
_PATH_REFUSAL = (
    "path must be relative, inside the repository, "
    "and free of backslashes and drive letters"
)


class WorktreeError(Exception):
    """A snapshot cannot be taken or read; the message is one line."""


def is_repo_relative(path: str) -> bool:
    """Return whether `path` is a safe repository-relative path.

    Safe means non-empty, relative, free of backslashes, NUL bytes, drive
    letters, and `..` parts. Every reader and writer of a path that comes from data calls
    this, so the writer refuses what the reader would.
    """
    posix = PurePosixPath(path)
    return not (
        not path
        or "\\" in path
        or "\0" in path
        or posix.is_absolute()
        or ".." in posix.parts
        or _DRIVE_RE.match(path) is not None
    )


def _path_refusal(path: str) -> str | None:
    """Return why `path` is not a safe repository-relative path, or None."""
    return None if is_repo_relative(path) else _PATH_REFUSAL


def _git(repo: Path, *args: str) -> bytes:
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=False,
            env=env,
        )
    except OSError as exc:
        raise WorktreeError(f"git failed: {type(exc).__name__}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise WorktreeError(f"git failed: {' '.join(detail.split())}")
    return result.stdout


def _decode(raw: bytes) -> str:
    """Decode a git path as UTF-8, so distinct paths never share a key."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WorktreeError(f"working tree path {raw!r}: not valid UTF-8") from exc


def _parse_status(output: bytes) -> list[tuple[str, bytes, bytes | None]]:
    """Split `status -z` output into (status, path, renamed-from) triples."""
    records = output.split(b"\0")
    if records and records[-1] == b"":
        records.pop()
    entries = []
    index = 0
    while index < len(records):
        record = records[index]
        status, raw_path = record[:2].decode("ascii", "replace"), record[3:]
        index += 1
        renamed_from = None
        if "R" in status or "C" in status:
            renamed_from = records[index] if index < len(records) else None
            index += 1
        entries.append((status, raw_path, renamed_from))
    return entries


def _content_hash(root: Path, raw_path: bytes) -> str:
    """Hash a path's content; a symlink is hashed by its target text, not followed."""
    path = root / os.fsdecode(raw_path)
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return DELETED
    except OSError:
        return UNREADABLE
    try:
        if stat.S_ISLNK(info.st_mode):
            digest = hashlib.sha256(os.fsencode(os.readlink(path)))
            return SYMLINK_PREFIX + digest.hexdigest()
        if not stat.S_ISREG(info.st_mode):
            return DIRECTORY
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(_READ_CHUNK):
                digest.update(chunk)
        return digest.hexdigest()
    except FileNotFoundError:
        return DELETED
    except OSError:
        return f"{UNREADABLE}:{info.st_size}:{info.st_mtime_ns}"


def _build_entry(
    root: Path, status: str, raw_path: bytes, renamed_from: str | None
) -> dict[str, str]:
    entry = {"status": status, "hash": _content_hash(root, raw_path)}
    if renamed_from is not None:
        entry["from"] = renamed_from
    return entry


def take_snapshot(repo: Path | str | None = None) -> dict[str, Any]:
    """Return the snapshot of the working tree of `repo` (default: the cwd)."""
    start = Path(repo) if repo is not None else Path.cwd()
    root = Path(os.fsdecode(_git(start, "rev-parse", "--show-toplevel").strip()))
    output = _git(
        root,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--renames",
    )
    entries: dict[str, dict[str, str]] = {}
    for status, raw_path, raw_renamed_from in _parse_status(output):
        path = _decode(raw_path)
        renamed_from = None if raw_renamed_from is None else _decode(raw_renamed_from)
        for checked in (path, renamed_from):
            if checked is not None and _path_refusal(checked) is not None:
                raise WorktreeError(f"working tree path {checked!r}: {_PATH_REFUSAL}")
        entries[path] = _build_entry(root, status, raw_path, renamed_from)
    return {"entries": entries}


def write_snapshot(repo: Path | str | None, out: Path | str) -> None:
    """Write the working-tree snapshot of `repo` to the file `out`."""
    data = take_snapshot(repo)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _snapshot_error(file: Path, reason: str) -> WorktreeError:
    return WorktreeError(f"snapshot {file}: {reason}")


def _checked_entry(file: Path, path: str, entry: Any) -> dict[str, str]:
    if _path_refusal(path) is not None:
        raise _snapshot_error(file, f"path {path!r}: {_PATH_REFUSAL}")
    if not isinstance(entry, dict):
        raise _snapshot_error(file, f"entry for {path!r} must be a JSON object")
    for key in entry:
        if key not in _ENTRY_KEYS:
            raise _snapshot_error(file, f"entry for {path!r} has unknown key {key}")
    for key in ("status", "hash"):
        if not isinstance(entry.get(key), str):
            raise _snapshot_error(file, f"entry for {path!r} has no {key}")
    renamed_from = entry.get("from")
    if "from" in entry and not isinstance(renamed_from, str):
        raise _snapshot_error(
            file, f"entry for {path!r} has a from that is not a path string"
        )
    if isinstance(renamed_from, str) and _path_refusal(renamed_from) is not None:
        raise _snapshot_error(file, f"path {renamed_from!r}: {_PATH_REFUSAL}")
    return entry


def load_snapshot(file: Path | str) -> dict[str, dict[str, str]]:
    """Read and shape-check a snapshot file; return its path -> entry map."""
    file = Path(file)
    try:
        text = file.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise _snapshot_error(file, "is missing") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise _snapshot_error(file, f"unreadable ({type(exc).__name__})") from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise _snapshot_error(file, "not valid JSON") from exc
    if not isinstance(data, dict):
        raise _snapshot_error(file, "must be a JSON object")
    entries = data.get("entries")
    if not isinstance(entries, dict):
        raise _snapshot_error(file, "has no entries object")
    return {path: _checked_entry(file, path, entry) for path, entry in entries.items()}


def _is_agent_memory(path: str) -> bool:
    return path.startswith(AGENT_MEMORY_PREFIX)


def write_worktree_changes(
    before: Path | str, after: Path | str, work_dir: Path | str
) -> dict[str, list[str]]:
    """Write and return `worktree.json`: the paths that differ across dispatch."""
    before_entries = load_snapshot(before)
    after_entries = load_snapshot(after)
    differing = sorted(
        path
        for path in before_entries.keys() | after_entries.keys()
        if before_entries.get(path) != after_entries.get(path)
    )
    result = {
        "changed": [p for p in differing if not _is_agent_memory(p)],
        "agent_memory": [p for p in differing if _is_agent_memory(p)],
    }
    workdir.write_json(work_dir, workdir.WORKTREE_FILE, result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot_parser = commands.add_parser(
        "snapshot", help="record the working-tree state"
    )
    snapshot_parser.add_argument("--out", required=True)
    snapshot_parser.add_argument("--repo", default=None)
    compare_parser = commands.add_parser("compare", help="write worktree.json")
    compare_parser.add_argument("--before", required=True)
    compare_parser.add_argument("--after", required=True)
    compare_parser.add_argument("--work-dir", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "snapshot":
            write_snapshot(args.repo, args.out)
        else:
            write_worktree_changes(args.before, args.after, args.work_dir)
    except (WorktreeError, workdir.WorkDirError) as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
