#!/usr/bin/env python3
"""Derive the competitive-analysis report filename from its target.

Usage: report_slug.py (<target> | --target-file PATH) [--date YYYY-MM-DD]

Give exactly one of the two. Untrusted or multi-line target text goes in a
file (`--target-file`), never into a shell-quoted argument. The file must be a
regular file of at most 64 KiB and is read as UTF-8.

Prints `competitive-analysis-<target-slug>-<date>.md`. The slug is a readable
part plus a 6-character hash of the normalized full target. The readable part
is the repo name for a URL (the hostname when the path is empty), the
directory name for a path, and the slugified text otherwise, capped at 60
characters. The hash keeps targets with the same readable part (same repo
under two owners, non-Latin text) from sharing a filename. Deterministic: the
same target and date give the same name.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

_TARGET_FILE_FLAG = "--target-file"
_FALLBACK_READABLE_PART = "target"
_MAX_READABLE_LENGTH = 60
_HASH_LENGTH = 6
_MAX_TARGET_BYTES = 64 * 1024
_USAGE_EXIT_STATUS = 2
_URL_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_PATH_START_RE = re.compile(r"^(?:[/~]|\.{1,2}[/\\]|[A-Za-z]:[/\\])")
_GIT_SUFFIX_RE = re.compile(r"\.git$", re.IGNORECASE)
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _last_nonempty_segment(parts: list[str]) -> str:
    return next((s for s in reversed(parts) if s), "")


def _strip_git_suffix(segment: str) -> str:
    return _GIT_SUFFIX_RE.sub("", segment)


def _is_scp_remote(text: str) -> bool:
    user, at_sign, remote_path = text.partition("@")
    has_host_and_path = ":" in remote_path
    return bool(at_sign and user and has_host_and_path and not _has_whitespace(text))


def _has_whitespace(text: str) -> bool:
    return any(char.isspace() for char in text)


def _looks_like_path(text: str) -> bool:
    if _PATH_START_RE.match(text):
        return True
    return ("/" in text or "\\" in text) and not _has_whitespace(text)


def _extract_url_source(text: str) -> str | None:
    try:
        parsed = urlparse(text)
        path_segment = _last_nonempty_segment(parsed.path.split("/"))
        return _strip_git_suffix(path_segment) or parsed.hostname or ""
    except ValueError:
        return None


def _extract_readable_source(target: str) -> str:
    text = target.strip()
    if _URL_RE.match(text):
        source = _extract_url_source(text)
        if source is not None:
            return source
    elif _is_scp_remote(text):
        remote_path = text.partition("@")[2]
        return _strip_git_suffix(_last_nonempty_segment(re.split(r"[/:]", remote_path)))
    elif _looks_like_path(text):
        return _strip_git_suffix(_last_nonempty_segment(re.split(r"[\\/]", text)))
    return text


def _build_readable_part(target: str) -> str:
    folded = unicodedata.normalize("NFKD", _extract_readable_source(target))
    ascii_text = folded.encode("ascii", "ignore").decode("ascii").lower()
    readable = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return readable[:_MAX_READABLE_LENGTH].strip("-") or _FALLBACK_READABLE_PART


def _normalize_identity_key(target: str) -> str:
    text = unicodedata.normalize("NFKC", target).strip().casefold()
    text = text.rstrip("/\\")
    return _strip_git_suffix(text).rstrip("/\\")


def slugify(target: str) -> str:
    digest = hashlib.sha256(_normalize_identity_key(target).encode("utf-8")).hexdigest()
    return f"{_build_readable_part(target)}-{digest[:_HASH_LENGTH]}"


def report_filename(target: str, date: str) -> str:
    return f"competitive-analysis-{slugify(target)}-{date}.md"


def _parse_iso_date_argument(value: str) -> str:
    if not _DATE_RE.fullmatch(value):
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {value!r}")
    try:
        datetime.date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a valid date: {value!r}") from exc
    return value


def _today_iso() -> str:
    """Today's date in the local timezone."""
    now = datetime.datetime.now(datetime.timezone.utc)
    return now.astimezone().date().isoformat()


def _fail(message: str) -> None:
    sys.stderr.write(f"{Path(sys.argv[0]).name}: {message}\n")
    sys.exit(_USAGE_EXIT_STATUS)


def _read_target_file(path: str) -> str:
    # O_NONBLOCK keeps open() from waiting on a FIFO that has no writer; the
    # fstat below then refuses anything that is not a regular file.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        _fail(f"cannot read {path}: {exc.strerror}")
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        _fail(f"{path} is not a regular file")
    with os.fdopen(descriptor, "rb") as handle:
        target_bytes = handle.read(_MAX_TARGET_BYTES + 1)
    if len(target_bytes) > _MAX_TARGET_BYTES:
        _fail(f"{path} is larger than {_MAX_TARGET_BYTES} bytes")
    return target_bytes.decode("utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("target", nargs="?", help="target text")
    source.add_argument(_TARGET_FILE_FLAG, help="read the target from this file")
    parser.add_argument(
        "--date",
        type=_parse_iso_date_argument,
        default=_today_iso(),
    )
    args = parser.parse_args(argv)
    if args.target_file is not None:
        target = _read_target_file(args.target_file)
    else:
        target = args.target
    print(report_filename(target, args.date))
    return 0


if __name__ == "__main__":
    sys.exit(main())
