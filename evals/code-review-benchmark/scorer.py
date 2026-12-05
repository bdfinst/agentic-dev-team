"""Hit/miss/noise scoring for the /code-review benchmark harness (#821).

A finding is a match for a ground-truth hunk when it names the same file and
its line falls within [hunk.start - tolerance, hunk.end + tolerance] — the
issue's own spec: "allow a configurable +/- N line tolerance, default 3,
since reviewers rarely flag the exact line of a fix." Every non-matching
finding is "unmatched," never "false positive" — it may be a real, different
issue the review correctly found.

`score_fixed` applies the same tolerance to the fix's new-side ranges on the
fixed revision. Its false-positive flag is a fix-hunk proxy: a finding on
lines the fix just wrote is suspect, but unmatched findings elsewhere are
still never called false positives.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

DEFAULT_TOLERANCE = 3

# Maps a hunk to its inclusive (start, end) line range, or None when empty.
_RangeOf = Callable[[dict[str, Any]], "tuple[int, int] | None"]


def _normalize_path(path: str) -> str:
    """Drop leading `./` segments only; a dot-directory like `.github` stays intact."""
    while path.startswith("./"):
        path = path.removeprefix("./")
    return path


def _old_side_range(hunk: dict[str, Any]) -> tuple[int, int]:
    return int(hunk["start_line"]), int(hunk["end_line"])


def _new_side_range(hunk: dict[str, Any]) -> tuple[int, int] | None:
    if int(hunk["new_count"]) == 0:
        return None
    return int(hunk["new_start"]), int(hunk["new_end"])


def has_new_side_lines(hunks: list[dict[str, Any]]) -> bool:
    """True when any hunk wrote lines on the fixed side (`new_count > 0`)."""
    return any(_new_side_range(hunk) is not None for hunk in hunks)


def _matches(
    finding: dict[str, Any],
    hunk: dict[str, Any],
    tolerance: int,
    range_of: _RangeOf = _old_side_range,
) -> bool:
    if _normalize_path(str(finding.get("file", ""))) != _normalize_path(
        str(hunk.get("file", ""))
    ):
        return False
    line = finding.get("line")
    if line is None:
        return False
    line_range = range_of(hunk)
    if line_range is None:
        return False
    start, end = line_range
    return start - tolerance <= int(line) <= end + tolerance


def _partition(
    findings: list[dict[str, Any]],
    hunks: list[dict[str, Any]],
    tolerance: int,
    range_of: _RangeOf,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split `findings` into those that match any of `hunks` (by `range_of`)
    and those that match none, each in input order."""
    inside: list[dict[str, Any]] = []
    outside: list[dict[str, Any]] = []
    for finding in findings:
        if any(_matches(finding, hunk, tolerance, range_of) for hunk in hunks):
            inside.append(finding)
        else:
            outside.append(finding)
    return inside, outside


def score(
    ground_truth_hunks: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    tolerance: int = DEFAULT_TOLERANCE,
) -> dict[str, Any]:
    """Score one case's findings against its ground truth.

    Returns `{"hit": bool, "matched": [...], "unmatched": [...]}`. `matched`
    holds the findings that overlapped a ground-truth hunk (with the same
    finding possibly matching more than one hunk collapsed to one entry);
    `unmatched` holds every other finding, verbatim.
    """
    matched, unmatched = _partition(
        findings, ground_truth_hunks, tolerance, _old_side_range
    )
    return {"hit": len(matched) > 0, "matched": matched, "unmatched": unmatched}


def score_fixed(
    ground_truth_hunks: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    tolerance: int = DEFAULT_TOLERANCE,
) -> dict[str, Any]:
    """Flag fixed-revision findings that land on the lines the fix wrote.

    Precondition: `has_new_side_lines(ground_truth_hunks)` is true. A fix that
    wrote no lines has nothing to flag, and deciding to skip such a case
    belongs to the caller, so this function never reports a skip.

    `ground_truth_hunks` are the fix's hunk dicts; only
    `new_start`/`new_end`/`new_count` are read. Returns `{"false_positive",
    "on_fix_lines", "elsewhere"}`. `on_fix_lines` holds the findings on the
    fix's new-side lines (the proxy false positives); `elsewhere` holds every
    other finding. These are not `score()`'s `matched`/`unmatched`: there a
    match is a good thing, here it is the suspect one. An empty hunk in a
    mixed fix adds no lines.
    """
    on_fix_lines, elsewhere = _partition(
        findings, ground_truth_hunks, tolerance, _new_side_range
    )
    return {
        "false_positive": len(on_fix_lines) > 0,
        "on_fix_lines": on_fix_lines,
        "elsewhere": elsewhere,
    }
