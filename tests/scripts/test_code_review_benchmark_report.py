"""Unit tests for the #821 benchmark harness's report generator."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "evals" / "code-review-benchmark"
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

import report


def _write_jsonl(path: Path, records) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in records)


def test_report_missed_defect_shows_an_addition_only_hunk_as_an_insertion_point(
    tmp_path: Path,
) -> None:
    """An addition-only hunk has an empty old range (`end_line < start_line`)."""
    _write_jsonl(
        tmp_path / "results.jsonl",
        [
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "3",
                "hit": False,
                "ground_truth_hunks": [
                    {"file": "lib/c.js", "start_line": 10, "end_line": 9},
                    {"file": "lib/d.js", "start_line": 5, "end_line": 6},
                    {"file": "lib/new.js", "start_line": 0, "end_line": -1},
                ],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r3.txt",
            }
        ],
    )
    text = report.build_report(tmp_path)
    assert (
        "- Ground truth: lib/c.js:10/11 (insertion); lib/d.js:5-6; "
        "lib/new.js:0/1 (insertion)" in text
    )


def test_report_recall_math_and_missed_defects(tmp_path: Path) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "1",
                "hit": True,
                "ground_truth_hunks": [
                    {"file": "lib/a.js", "start_line": 1, "end_line": 2}
                ],
                "findings": [],
                "unmatched_findings": [{"file": "x", "line": 1}],
                "raw_output_path": "r1.txt",
            },
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "2",
                "hit": False,
                "ground_truth_hunks": [
                    {"file": "lib/b.js", "start_line": 5, "end_line": 6}
                ],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r2.txt",
                "description": "cache bug",
            },
        ],
    )
    _write_jsonl(
        tmp_path / "skipped.jsonl",
        [
            {
                "dataset": "defects4j",
                "project": "Lang",
                "bug_id": "9",
                "skipped": True,
                "reason": "checkout failed",
            }
        ],
    )

    text = report.build_report(tmp_path)

    assert "Overall recall: 1/2 (50%)" in text
    assert "Skipped: 1" in text
    assert "| bugsjs | 1 | 2 | 50% |" in text
    assert "### bugsjs / Bower / bug 2" in text
    assert "lib/b.js:5-6" in text
    assert "cache bug" in text
    assert "Average unmatched findings per hit run: 1.0" in text
    assert "defects4j / Lang / bug 9: checkout failed" in text


def test_report_test_verification_section_when_present(tmp_path: Path) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "1",
                "hit": True,
                "ground_truth_hunks": [],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r1.txt",
                "test_verification": {
                    "configured": True,
                    "ran": True,
                    "reproduced": True,
                },
            },
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "2",
                "hit": False,
                "ground_truth_hunks": [],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r2.txt",
                "test_verification": {
                    "configured": True,
                    "ran": True,
                    "reproduced": False,
                },
            },
        ],
    )
    text = report.build_report(tmp_path)
    assert "## Test verification" in text
    assert "Buggy revision reproduced a failing test: 1/2" in text


def test_report_omits_test_verification_section_when_absent(tmp_path: Path) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "1",
                "hit": True,
                "ground_truth_hunks": [],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r1.txt",
            }
        ],
    )
    text = report.build_report(tmp_path)
    assert "## Test verification" not in text


def test_report_no_results_is_well_formed(tmp_path: Path) -> None:
    text = report.build_report(tmp_path)
    assert "Overall recall: n/a (0 attempted)" in text
    assert "None — every attempted bug was hit." in text
    assert "No hit runs to compute noise from." in text


def test_report_total_cost_sums_results_and_skipped(tmp_path: Path) -> None:
    """#1000: total cost is a sum across BOTH results.jsonl and
    skipped.jsonl — a case skipped for "unparseable --json output" still
    paid for a real dispatch."""
    _write_jsonl(
        tmp_path / "results.jsonl",
        [
            {
                "dataset": "defects4j",
                "project": "Lang",
                "bug_id": "29",
                "hit": True,
                "ground_truth_hunks": [],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r1.txt",
                "cost_usd": 4.48,
            },
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "1",
                "hit": False,
                "ground_truth_hunks": [],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r2.txt",
                "cost_usd": 1.29,
            },
        ],
    )
    _write_jsonl(
        tmp_path / "skipped.jsonl",
        [
            {
                "dataset": "defects4j",
                "project": "Lang",
                "bug_id": "23",
                "skipped": True,
                "reason": "unparseable --json output",
                "cost_usd": 0.75,
            },
            {
                "dataset": "defects4j",
                "project": "Lang",
                "bug_id": "9",
                "skipped": True,
                "reason": "checkout failed",
                "cost_usd": None,
            },
        ],
    )

    text = report.build_report(tmp_path)
    assert "Total cost: $6.52" in text


def test_report_total_cost_defaults_missing_field_to_zero(tmp_path: Path) -> None:
    """Records with no `cost_usd` key at all (older results, pre-#1000)
    must not crash the report — they contribute $0.00."""
    _write_jsonl(
        tmp_path / "results.jsonl",
        [
            {
                "dataset": "bugsjs",
                "project": "Bower",
                "bug_id": "1",
                "hit": True,
                "ground_truth_hunks": [],
                "findings": [],
                "unmatched_findings": [],
                "raw_output_path": "r1.txt",
            }
        ],
    )
    text = report.build_report(tmp_path)
    assert "Total cost: $0.00" in text


def test_write_report_creates_results_dir(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "results"
    path = report.write_report(target)
    assert path.is_file()
    assert path.parent == target


def _case(
    bug_id: str,
    *,
    buggy_finding_count: int = 0,
    hit: bool = False,
    fixed_review: dict | None = None,
) -> dict:
    record = {
        "dataset": "defects4j",
        "project": "Lang",
        "bug_id": bug_id,
        "hit": hit,
        "ground_truth_hunks": [],
        "findings": [{"file": "A.java", "line": n} for n in range(buggy_finding_count)],
        "unmatched_findings": [],
        "raw_output_path": f"r{bug_id}.txt",
    }
    if fixed_review is not None:
        record["fixed_review"] = fixed_review
    return record


def _completed_fixed(
    finding_count: int, *, false_positive: bool = False, cost_usd: float = 1.0
) -> dict:
    return {
        "findings": [{"file": "A.java", "line": n} for n in range(finding_count)],
        "false_positive": false_positive,
        "cost_usd": cost_usd,
    }


def _skipped_fixed(reason: str = "fixed checkout failed") -> dict:
    return {
        "findings": [],
        "false_positive": False,
        "cost_usd": None,
        "skipped": True,
        "reason": reason,
    }


def _report_for(tmp_path: Path, records: list[dict]) -> str:
    _write_jsonl(tmp_path / "results.jsonl", records)
    return report.build_report(tmp_path)


def test_report_preset_flags_report_full_recall_and_full_false_positive_rate(
    tmp_path: Path,
) -> None:
    text = _report_for(
        tmp_path,
        [
            _case(
                "1",
                buggy_finding_count=4,
                hit=True,
                fixed_review=_completed_fixed(3, false_positive=True),
            )
        ],
    )

    assert "Overall recall: 1/1 (100%)" in text
    assert "Fixed-revision false-positive rate (fix-hunk proxy): 1/1 (100%)" in text
    assert "Buggy-revision findings per case: 4.0 (4 findings over 1 case)" in text
    assert "Fixed-revision findings per case: 3.0 (3 findings over 1 case)" in text


def test_report_fixed_findings_per_case_averages_over_completed_reviews(
    tmp_path: Path,
) -> None:
    text = _report_for(
        tmp_path,
        [
            _case("1", fixed_review=_completed_fixed(2)),
            _case("2", fixed_review=_completed_fixed(0)),
            _case("3", fixed_review=_completed_fixed(4)),
        ],
    )

    assert "Fixed-revision findings per case: 2.0 (6 findings over 3 cases)" in text


def test_report_buggy_findings_per_case_averages_over_all_runs(tmp_path: Path) -> None:
    text = _report_for(
        tmp_path,
        [_case("1", buggy_finding_count=1), _case("2", buggy_finding_count=4)],
    )

    assert "Buggy-revision findings per case: 2.5 (5 findings over 2 cases)" in text


def test_report_fixed_findings_per_case_excludes_skipped_and_absent(
    tmp_path: Path,
) -> None:
    text = _report_for(
        tmp_path,
        [
            _case("1", fixed_review=_completed_fixed(5)),
            _case("2", fixed_review=_skipped_fixed()),
            _case("3"),
        ],
    )

    assert "Fixed-revision findings per case: 5.0 (5 findings over 1 case)" in text


def test_report_empty_review_has_zero_recall_and_zero_false_positives(
    tmp_path: Path,
) -> None:
    text = _report_for(tmp_path, [_case("1", fixed_review=_completed_fixed(0))])

    assert "Overall recall: 0/1 (0%)" in text
    assert "Fixed-revision false-positive rate (fix-hunk proxy): 0/1 (0%)" in text
    assert "Buggy-revision findings per case: 0.0 (0 findings over 1 case)" in text
    assert "Fixed review skipped: 0" in text


def test_report_false_positive_rate_excludes_skipped_and_absent_from_denominator(
    tmp_path: Path,
) -> None:
    text = _report_for(
        tmp_path,
        [
            _case("1", fixed_review=_completed_fixed(1, false_positive=True)),
            _case("2", fixed_review=_completed_fixed(0)),
            _case("3", fixed_review=_completed_fixed(2, false_positive=True)),
            _case("4", fixed_review=_skipped_fixed()),
            _case("5"),
        ],
    )

    assert "Fixed-revision false-positive rate (fix-hunk proxy): 2/3 (67%)" in text
    assert "Fixed review skipped: 1" in text
    assert "No fixed review recorded: 1" in text


def test_report_breaks_skipped_fixed_reviews_down_by_reason_most_frequent_first(
    tmp_path: Path,
) -> None:
    text = _report_for(
        tmp_path,
        [
            _case("1", fixed_review=_skipped_fixed("fixed checkout failed")),
            _case("2", fixed_review=_skipped_fixed("unparseable --json output")),
            _case("3", fixed_review=_skipped_fixed("unparseable --json output")),
            _case("4", fixed_review=_skipped_fixed("unparseable --json output")),
            _case("5", fixed_review=_skipped_fixed("fixed checkout failed")),
            _case("6", fixed_review=_skipped_fixed("fixed dispatch timed out")),
        ],
    )

    assert (
        "Fixed review skipped: 6\n"
        "  - unparseable --json output: 3\n"
        "  - fixed checkout failed: 2\n"
        "  - fixed dispatch timed out: 1\n"
    ) in text


def test_report_shows_a_skipped_fixed_review_without_a_reason_as_no_reason_recorded(
    tmp_path: Path,
) -> None:
    no_reason = _skipped_fixed()
    del no_reason["reason"]
    text = _report_for(tmp_path, [_case("1", fixed_review=no_reason)])

    assert "Fixed review skipped: 1\n  - no reason recorded: 1\n" in text


def test_report_has_no_skip_breakdown_when_no_fixed_review_was_skipped(
    tmp_path: Path,
) -> None:
    text = _report_for(tmp_path, [_case("1", fixed_review=_completed_fixed(0))])

    assert "Fixed review skipped: 0\nNo fixed review recorded: 0\n" in text


def test_report_false_positive_rate_is_not_available_when_no_review_completed(
    tmp_path: Path,
) -> None:
    text = _report_for(
        tmp_path,
        [_case("1", fixed_review=_skipped_fixed()), _case("2")],
    )

    assert (
        "Fixed-revision false-positive rate (fix-hunk proxy): n/a (0 completed)" in text
    )
    assert "Fixed-revision findings per case: n/a (0 completed)" in text
    assert "Fixed review skipped: 1" in text
    assert "No fixed review recorded: 1" in text


@pytest.mark.parametrize(
    "fixed_review_form",
    [
        pytest.param(None, id="absent"),
        pytest.param({"fixed_review": None}, id="explicit-null"),
    ],
)
def test_report_omits_fixed_metrics_when_no_record_has_a_fixed_review(
    tmp_path: Path, fixed_review_form: dict | None
) -> None:
    records = [
        {**_case("1", buggy_finding_count=2), **(fixed_review_form or {})},
        {**_case("2"), **(fixed_review_form or {})},
    ]

    text = _report_for(tmp_path, records)

    assert "No fixed review was run." in text
    assert "Fixed-revision false-positive rate" not in text
    assert "Fixed-revision findings per case" not in text
    assert "Fixed review skipped" not in text
    assert "No fixed review recorded" not in text
    assert "Buggy-revision findings per case: 1.0 (2 findings over 2 cases)" in text


def test_report_buggy_findings_per_case_ignores_skipped_jsonl_rows(
    tmp_path: Path,
) -> None:
    _write_jsonl(
        tmp_path / "skipped.jsonl",
        [
            {
                "dataset": "defects4j",
                "project": "Lang",
                "bug_id": "9",
                "skipped": True,
                "reason": "unparseable --json output",
                "findings": [{"file": "A.java", "line": n} for n in range(10)],
            }
        ],
    )
    text = _report_for(
        tmp_path,
        [_case("1", buggy_finding_count=1), _case("2", buggy_finding_count=4)],
    )

    assert "Buggy-revision findings per case: 2.5 (5 findings over 2 cases)" in text


def test_report_singular_finding_wording_for_one_finding_over_one_case(
    tmp_path: Path,
) -> None:
    text = _report_for(tmp_path, [_case("1", buggy_finding_count=1)])

    assert "Buggy-revision findings per case: 1.0 (1 finding over 1 case)" in text


def test_report_total_cost_counts_top_level_cost_not_nested_fixed_review_cost(
    tmp_path: Path,
) -> None:
    record = _case("1", fixed_review=_completed_fixed(0, cost_usd=1.25))
    record["cost_usd"] = 3.0  # already includes the fixed review's 1.25

    text = _report_for(tmp_path, [record])

    assert "Total cost: $3.00" in text


def test_report_with_no_results_states_no_fixed_review_was_run(tmp_path: Path) -> None:
    text = report.build_report(tmp_path)

    assert "No fixed review was run." in text
    assert "Buggy-revision findings per case: n/a (0 cases)" in text


def test_report_noise_line_wording_is_unchanged_with_fixed_reviews(
    tmp_path: Path,
) -> None:
    hit = _case("1", hit=True, fixed_review=_completed_fixed(1))
    hit["unmatched_findings"] = [{"file": "x", "line": 1}, {"file": "y", "line": 2}]

    text = _report_for(tmp_path, [hit])

    assert "Average unmatched findings per hit run: 2.0" in text
