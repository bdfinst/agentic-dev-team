"""Unit tests for the #821 benchmark harness's hit/miss/noise scorer."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "evals" / "code-review-benchmark"
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

import cli
import scorer

_HUNK = {"file": "src/a.js", "start_line": 10, "end_line": 12}


def test_hit_exact_line() -> None:
    result = scorer.score([_HUNK], [{"file": "src/a.js", "line": 11}])
    assert result["hit"] is True
    assert len(result["matched"]) == 1
    assert result["unmatched"] == []


def test_hit_within_default_tolerance() -> None:
    # tolerance=3, hunk is 10-12, so line 15 (12+3) is within range, 16 is not.
    assert scorer.score([_HUNK], [{"file": "src/a.js", "line": 15}])["hit"] is True
    assert scorer.score([_HUNK], [{"file": "src/a.js", "line": 16}])["hit"] is False


def test_miss_wrong_file() -> None:
    result = scorer.score([_HUNK], [{"file": "src/other.js", "line": 11}])
    assert result["hit"] is False
    assert len(result["unmatched"]) == 1


def test_miss_no_findings() -> None:
    result = scorer.score([_HUNK], [])
    assert result["hit"] is False
    assert result["matched"] == []
    assert result["unmatched"] == []


def test_unmatched_findings_are_noise_not_false_positives() -> None:
    findings = [
        {"file": "src/a.js", "line": 11},  # matches
        {"file": "src/b.js", "line": 3},  # unrelated real finding
        {"file": "src/c.js", "line": 99},  # unrelated real finding
    ]
    result = scorer.score([_HUNK], findings)
    assert result["hit"] is True
    assert len(result["matched"]) == 1
    assert len(result["unmatched"]) == 2


def test_tolerance_is_configurable() -> None:
    findings = [{"file": "src/a.js", "line": 20}]
    assert scorer.score([_HUNK], findings, tolerance=0)["hit"] is False
    assert scorer.score([_HUNK], findings, tolerance=8)["hit"] is True


def test_finding_missing_line_never_matches() -> None:
    result = scorer.score([_HUNK], [{"file": "src/a.js", "line": None}])
    assert result["hit"] is False


def test_path_normalization_ignores_leading_dot_slash() -> None:
    result = scorer.score([_HUNK], [{"file": "./src/a.js", "line": 11}])
    assert result["hit"] is True


def test_path_normalization_keeps_a_leading_dot_of_a_dot_directory() -> None:
    hunk = {"file": ".github/x.yml", "start_line": 1, "end_line": 1}
    assert scorer.score([hunk], [{"file": "github/x.yml", "line": 1}])["hit"] is False
    assert scorer.score([hunk], [{"file": ".github/x.yml", "line": 1}])["hit"] is True


def test_path_normalization_matches_dot_slash_prefixed_to_plain_path() -> None:
    hunk = {"file": "a/b", "start_line": 1, "end_line": 1}
    assert scorer.score([hunk], [{"file": "./a/b", "line": 1}])["hit"] is True


# --- score_fixed: fixed-revision false-positive proxy (new-side ranges) ---

_OLD_SIDE_START = 100  # far from every new-side range: a read of it would show
_OLD_SIDE_END = 102


def _fix_hunk(file: str, new_start: int, new_end: int) -> dict:
    """A fix hunk as `Hunk.to_dict()` emits it; `new_end < new_start` is empty."""
    return {
        "file": file,
        "start_line": _OLD_SIDE_START,
        "end_line": _OLD_SIDE_END,
        "new_start": new_start,
        "new_end": new_end,
        "new_count": max(new_end - new_start + 1, 0),
    }


def _skipped_fix_result(findings: list[dict]) -> dict:
    """What `score_fixed` returns when the fix wrote no new-side lines."""
    return {
        "skipped": True,
        "reason": scorer.NO_NEW_SIDE_LINES_REASON,
        "false_positive": False,
        "on_fix_lines": [],
        "elsewhere": findings,
    }


def _deletion_only_hunk(file: str, at: int) -> dict:
    return _fix_hunk(file, at, at - 1)


_A_JAVA_FIX = [_fix_hunk("A.java", 10, 12)]
_BOUNDARY_TOLERANCE = 2


@pytest.mark.parametrize(
    ("file", "line", "expected"),
    [
        ("A.java", 14, True),
        ("A.java", 15, False),
        ("A.java", 8, True),
        ("A.java", 7, False),
        ("B.java", 11, False),
    ],
)
def test_fixed_flag_at_range_boundary(file: str, line: int, expected: bool) -> None:
    result = scorer.score_fixed(
        _A_JAVA_FIX, [{"file": file, "line": line}], tolerance=_BOUNDARY_TOLERANCE
    )
    assert result["false_positive"] is expected


def test_fixed_tolerance_zero_matches_only_inside_the_range() -> None:
    findings = [{"file": "A.java", "line": 12}, {"file": "A.java", "line": 13}]
    result = scorer.score_fixed(_A_JAVA_FIX, findings, tolerance=0)
    assert result["on_fix_lines"] == [findings[0]]
    assert result["elsewhere"] == [findings[1]]
    assert result["false_positive"] is True


def test_fixed_finding_without_a_line_never_matches() -> None:
    findings = [{"file": "A.java", "line": 13}, {"file": "A.java"}]
    result = scorer.score_fixed(_A_JAVA_FIX, findings, tolerance=0)
    assert result["false_positive"] is False
    assert result["elsewhere"] == findings


def test_fixed_any_hunk_in_any_file_counts() -> None:
    hunks = [_fix_hunk("A.java", 10, 12), _fix_hunk("B.java", 40, 41)]
    result = scorer.score_fixed(hunks, [{"file": "B.java", "line": 41}], tolerance=0)
    assert result["false_positive"] is True


def test_fixed_path_normalization_ignores_leading_dot_slash() -> None:
    result = scorer.score_fixed(
        _A_JAVA_FIX, [{"file": "./A.java", "line": 11}], tolerance=0
    )
    assert result["false_positive"] is True


def test_fixed_ignores_the_old_side_range() -> None:
    old_side_line = (_OLD_SIDE_START + _OLD_SIDE_END) // 2
    result = scorer.score_fixed(
        _A_JAVA_FIX, [{"file": "A.java", "line": old_side_line}], tolerance=0
    )
    assert result["false_positive"] is False
    assert result["skipped"] is False


def test_fixed_deletion_only_fix_is_skipped_with_a_reason() -> None:
    hunks = [_deletion_only_hunk("A.java", 10), _deletion_only_hunk("B.java", 20)]
    findings = [{"file": "A.java", "line": 10}]
    result = scorer.score_fixed(hunks, findings)
    assert result == _skipped_fix_result(findings)


def test_fixed_fix_without_hunks_is_skipped() -> None:
    findings = [{"file": "A.java", "line": 10}]
    result = scorer.score_fixed([], findings)
    assert result == _skipped_fix_result(findings)


def test_fixed_mixed_fix_is_not_skipped() -> None:
    hunks = [_deletion_only_hunk("B.java", 20), _fix_hunk("A.java", 10, 12)]
    result = scorer.score_fixed(hunks, [{"file": "A.java", "line": 11}], tolerance=0)
    assert result["skipped"] is False
    assert result["reason"] is None
    assert result["false_positive"] is True


def test_fixed_empty_hunk_in_a_mixed_fix_adds_no_lines() -> None:
    hunks = [_deletion_only_hunk("B.java", 20), _fix_hunk("A.java", 10, 12)]
    result = scorer.score_fixed(
        hunks, [{"file": "B.java", "line": 20}], tolerance=_BOUNDARY_TOLERANCE
    )
    assert result["skipped"] is False
    assert result["false_positive"] is False


def test_fixed_unmatched_findings_elsewhere_are_not_false_positives() -> None:
    result = scorer.score_fixed(_A_JAVA_FIX, [{"file": "C.java", "line": 11}])
    assert result["false_positive"] is False
    assert len(result["elsewhere"]) == 1


@pytest.mark.parametrize(
    ("hunks", "expected"),
    [
        ([], False),
        ([_deletion_only_hunk("A.java", 10), _deletion_only_hunk("B.java", 20)], False),
        ([_deletion_only_hunk("B.java", 20), _fix_hunk("A.java", 10, 12)], True),
    ],
    ids=["no-hunks", "deletion-only", "mixed"],
)
def test_has_new_side_lines(hunks: list[dict], expected: bool) -> None:
    assert scorer.has_new_side_lines(hunks) is expected


def test_default_tolerance_is_three() -> None:
    assert scorer.DEFAULT_TOLERANCE == 3


def test_score_fixed_default_tolerance_matches_the_cli_default() -> None:
    cli_default = cli._build_parser().parse_args(["--dataset", "defects4j"]).tolerance
    score_fixed_default = (
        inspect.signature(scorer.score_fixed).parameters["tolerance"].default
    )
    assert score_fixed_default == cli_default == scorer.DEFAULT_TOLERANCE
