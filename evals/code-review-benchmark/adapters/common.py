"""Shared primitives for the Defects4J / BugsJS /code-review benchmark harness (#821).

BenchmarkCase is the common record both dataset adapters normalize to.
unified_diff_hunks() parses a standard unified diff (a real Defects4J patch
and BugsJS's git-diff output, both plain `diff --git` / `--- a/...` /
`+++ b/...` / `@@ -a,b +c,d @@` format) into per-hunk line ranges. Ground
truth uses the OLD-file ("-") side of each hunk, because /code-review runs
against the buggy (pre-fix) checkout, whose line numbers match the old-file
side of a buggy -> fixed diff. The new-file ("+") side is kept alongside for
reviewing the fixed revision.

The parser does not know the diff direction. BugsJS diffs buggy -> fixed. A
Defects4J `.src.patch` runs the other way, fixed -> buggy, so that adapter
calls `Hunk.swapped()` to restore old = buggy and new = fixed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any, Literal

# `path` is unset for the `+++ /dev/null` header of a deleted file.
_FILE_HEADER_RE = re.compile(
    r"^\+\+\+ (?:b/(?P<path>.+?)|/dev/null)(?:\t.*)?$", re.MULTILINE
)
_HUNK_HEADER_RE = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? "
    r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@",
    re.MULTILINE,
)
_DIFF_GIT_RE = re.compile(r"^diff --git a/.+? b/(?P<path>.+)$")


Revision = Literal["buggy", "fixed"]


def pick_revision(revision: str, *, buggy: str, fixed: str) -> str:
    """Return `buggy` or `fixed` per `revision`; any other value is a caller bug."""
    if revision == "buggy":
        return buggy
    if revision == "fixed":
        return fixed
    raise ValueError(f"revision must be 'buggy' or 'fixed', got {revision!r}")


@dataclass
class Hunk:
    file: str
    old_start: int
    old_end: int
    new_start: int
    new_end: int
    new_count: int

    def swapped(self) -> Hunk:
        """The same hunk with old and new sides exchanged (the diff reversed).

        An empty side keeps the `end == start - 1` rule, so `new_count` is the
        old range's length (0 when that range is empty). A renamed file is
        unsupported: the hunk carries one path for both sides.
        """
        return Hunk(
            file=self.file,
            old_start=self.new_start,
            old_end=self.new_end,
            new_start=self.old_start,
            new_end=self.old_end,
            new_count=self.old_end - self.old_start + 1,
        )

    def to_dict(self) -> dict[str, Any]:
        """Old-side range under `start_line`/`end_line` (buggy-side scoring reads
        these); new-side range under `new_*` (fixed-side scoring reads these)."""
        return {
            "file": self.file,
            "start_line": self.old_start,
            "end_line": self.old_end,
            "new_start": self.new_start,
            "new_end": self.new_end,
            "new_count": self.new_count,
        }


@dataclass
class BenchmarkCase:
    dataset: str  # "defects4j" | "bugsjs"
    project: str
    bug_id: str
    language: str  # "java" | "javascript"
    ground_truth_files: list[str] = field(default_factory=list)
    ground_truth_hunks: list[dict[str, Any]] = field(default_factory=list)
    description: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def case_id(self) -> str:
        return f"{self.dataset}:{self.project}:{self.bug_id}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_unsafe_path(path: str | None) -> bool:
    """True for a header path that is absolute or climbs out with a `..` part."""
    if path is None:
        return False
    return path.startswith("/") or ".." in PurePosixPath(path).parts


def _range_end(start: int, count: int) -> int:
    """Last line of a hunk side; `start - 1` (an empty range) when `count` is 0."""
    return start + count - 1


def unified_diff_hunks(diff_text: str) -> list[Hunk]:
    """Parse a unified diff into per-hunk old-side and new-side line ranges.

    A side with a zero count is empty: `end == start - 1` (a deletion-only
    hunk has an empty new side, an addition-only hunk an empty old side).
    Skips binary diffs (no `+++ b/` header pair for a `diff --git` block) and
    deleted files (`+++ /dev/null` clears the current file, so their hunks
    are dropped and cannot be attributed to the previous file). A header path
    that is absolute or has a `..` component is treated the same way, so a
    crafted diff cannot point ground truth outside the checkout. Multiple
    files and multiple hunks per file are both supported — each hunk keeps
    its own file, taken from the nearest preceding `+++ b/<path>` header.
    """
    hunks: list[Hunk] = []
    current_file: str | None = None
    lines = diff_text.splitlines()
    for line in lines:
        file_match = _FILE_HEADER_RE.match(line)
        if file_match:
            path = file_match.group("path")
            current_file = None if _is_unsafe_path(path) else path
            continue
        hunk_match = _HUNK_HEADER_RE.match(line)
        if hunk_match and current_file is not None:
            old_start = int(hunk_match.group("old_start"))
            old_count = int(hunk_match.group("old_count") or "1")
            new_start = int(hunk_match.group("new_start"))
            new_count = int(hunk_match.group("new_count") or "1")
            old_end = _range_end(old_start, old_count)
            new_end = _range_end(new_start, new_count)
            hunks.append(
                Hunk(
                    file=current_file,
                    old_start=old_start,
                    old_end=old_end,
                    new_start=new_start,
                    new_end=new_end,
                    new_count=new_count,
                )
            )
    return hunks


def run_with_timeout(
    seconds: int,
    argv: Sequence[str],
    **kwargs: Any,
) -> subprocess.CompletedProcess:
    """Run `argv` with a wall-clock cap. Mirrors
    `plugins/dev-team/hooks/mutation_adapters/lib.py`'s `run_with_timeout`:
    prefers `timeout`/`gtimeout` on PATH, falls back to `subprocess.run(timeout=...)`.
    Callers pass `check=False` (the default) to inspect the exit code themselves.
    """
    kwargs.setdefault("check", False)
    timeout_bin = shutil.which("timeout") or shutil.which("gtimeout")
    if timeout_bin is not None:
        return subprocess.run([timeout_bin, str(seconds), *argv], **kwargs)  # noqa: PLW1510  # check is guaranteed present via kwargs.setdefault above
    sys.stderr.write(
        "code-review-benchmark: timeout unavailable (install coreutils for "
        "gtimeout); run is unbounded\n"
    )
    try:
        return subprocess.run(list(argv), timeout=seconds, **kwargs)  # noqa: PLW1510  # check is guaranteed present via kwargs.setdefault above
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(
            args=list(argv),
            returncode=124,
            stdout=exc.stdout or b"",
            stderr=exc.stderr or b"",
        )
