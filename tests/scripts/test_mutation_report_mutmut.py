"""mutation_report's parsed-data entry points, which mutmut results use."""

from __future__ import annotations

import mutation_report
import pytest
from _mutation_kill_loop_python_test_helpers import _killed, _report, _survived


def test_score_data_scores_parsed_results():
    summary = mutation_report.score_data(
        _report(
            _killed("a", "src/a.py", 1),
            _killed("b", "src/a.py", 2),
            _survived("c", "src/a.py", 3),
        )
    )

    assert (summary.killed, summary.survived) == (2, 1)
    assert summary.honest_score == pytest.approx(2 / 3 * 100)


def test_survivors_from_data_filters_to_one_file_by_basename():
    report = _report(
        _survived("a", "src/a.py", 1),
        _survived("b", "src/b.py", 2),
        _killed("c", "src/a.py", 3),
    )

    grouped = mutation_report.survivors_from_data(report, "a.py")

    assert [m["id"] for m in grouped["mutmut"]] == ["a"]
