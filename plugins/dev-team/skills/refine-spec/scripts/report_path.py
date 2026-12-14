"""Choose the path of a /refine-spec report so it never overwrites another.

A report is `refine-spec-<slug>-<YYYY-MM-DD>.md`; when that name is taken the
path takes the first free suffix `-2`, `-3`, and so on. The only I/O is
listing the report directory's own entries, never its subdirectories.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

MAX_SLUG_LENGTH = 60
FALLBACK_SLUG = "spec"
REPORT_PREFIX = "refine-spec-"
REPORT_SUFFIX = ".md"

_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_DATE_RE = re.compile(_DATE)
DATE_ERROR = "date must be YYYY-MM-DD, got {value!r}"
_WORD_RE = re.compile(r"[a-z0-9]+")
_LETTER_RE = re.compile(r"[a-z]")


class ReportPlan(NamedTuple):
    """Where to write the report, and the report this one follows, if any."""

    path: Path
    previous: str | None


def is_report_date(value: str) -> bool:
    """Return whether `value` is a `YYYY-MM-DD` date string."""
    return _DATE_RE.fullmatch(value) is not None


def slugify(hint: str) -> str:
    """Return lowercase ASCII words joined by hyphens, at most 60 characters.

    Accents fold to their base letter. The slug is cut at a word boundary; a
    single word longer than the limit is cut mid-word. A hint with no ASCII
    word, or only digits, becomes `spec`.
    """
    folded = unicodedata.normalize("NFKD", hint).encode("ascii", "ignore").decode()
    words = _WORD_RE.findall(folded.lower())
    slug = ""
    for word in words:
        candidate = f"{slug}-{word}" if slug else word
        if len(candidate) > MAX_SLUG_LENGTH:
            slug = slug or word[:MAX_SLUG_LENGTH]
            break
        slug = candidate
    return slug if _LETTER_RE.search(slug) else FALLBACK_SLUG


def _report_name(slug: str, date: str, copy: int) -> str:
    suffix = f"-{copy}" if copy > 1 else ""
    return f"{REPORT_PREFIX}{slug}-{date}{suffix}{REPORT_SUFFIX}"


def _first_free_copy(report_dir: Path, slug: str, date: str) -> int:
    copy = 1
    while os.path.lexists(report_dir / _report_name(slug, date, copy)):
        copy += 1
    return copy


def _report_key(pattern: re.Pattern[str], name: str) -> tuple[str, int] | None:
    match = pattern.fullmatch(name)
    if match is None:
        return None
    return match["date"], int(match["copy"] or 1)


def _previous_report(
    report_dir: Path, slug: str, newest: tuple[str, int]
) -> str | None:
    """Return the latest report with exactly `slug` that sorts before `newest`."""
    if not report_dir.is_dir():
        return None
    pattern = re.compile(
        re.escape(f"{REPORT_PREFIX}{slug}-")
        + rf"(?P<date>{_DATE})(?:-(?P<copy>[0-9]+))?"
        + re.escape(REPORT_SUFFIX)
    )
    earlier = [
        (key, entry.name)
        for entry in report_dir.iterdir()
        if entry.is_file()
        and (key := _report_key(pattern, entry.name)) is not None
        and key < newest
    ]
    return max(earlier)[1] if earlier else None


def plan_report(report_dir: Path | str, hint: str, date: str) -> ReportPlan:
    """Return the report path for `hint` on `date`, and the previous report's name.

    `date` is `YYYY-MM-DD`. The report directory need not exist; this function
    does not create it.
    """
    if not is_report_date(date):
        raise ValueError(DATE_ERROR.format(value=date))
    report_dir = Path(report_dir)
    slug = slugify(hint)
    copy = _first_free_copy(report_dir, slug, date)
    path = report_dir / _report_name(slug, date, copy)
    return ReportPlan(path, _previous_report(report_dir, slug, (date, copy)))
