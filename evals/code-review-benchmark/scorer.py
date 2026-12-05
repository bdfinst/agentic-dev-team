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

NO_NEW_SIDE_LINES_REASON = "fix has no new-side lines (deletion-only or no hunks)"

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
    matched: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    for finding in findings:
        if any(_matches(finding, hunk, tolerance) for hunk in ground_truth_hunks):
            matched.append(finding)
        else:
            unmatched.append(finding)
    return {"hit": len(matched) > 0, "matched": matched, "unmatched": unmatched}


def score_fixed(
    hunks: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    tolerance: int = DEFAULT_TOLERANCE,
) -> dict[str, Any]:
    """Flag fixed-revision findings that land on the lines the fix wrote.

    `hunks` are the fix's hunk dicts; only `new_start`/`new_end`/`new_count`
    are read. Returns `{"skipped", "reason", "false_positive", "on_fix_lines",
    "elsewhere"}`. `on_fix_lines` holds the findings on the fix's new-side lines
    (the proxy false positives); `elsewhere` holds every other finding. These
    are not `score()`'s `matched`/`unmatched`: there a match is a good thing,
    here it is the suspect one. When every new-side range is empty (a deletion-only fix, or
    no hunks) there are no fixed-side lines to flag, so the result is skipped
    with a reason and `false_positive` False; an empty hunk in a mixed fix
    adds no lines but does not skip the case.
    """
    if not has_new_side_lines(hunks):
        return {
            "skipped": True,
            "reason": NO_NEW_SIDE_LINES_REASON,
            "false_positive": False,
            "on_fix_lines": [],
            "elsewhere": list(findings),
        }
    on_fix_lines: list[dict[str, Any]] = []
    elsewhere: list[dict[str, Any]] = []
    for finding in findings:
        if any(_matches(finding, hunk, tolerance, _new_side_range) for hunk in hunks):
            on_fix_lines.append(finding)
        else:
            elsewhere.append(finding)
    return {
        "skipped": False,
        "reason": None,
        "false_positive": len(on_fix_lines) > 0,
        "on_fix_lines": on_fix_lines,
        "elsewhere": elsewhere,
    }
