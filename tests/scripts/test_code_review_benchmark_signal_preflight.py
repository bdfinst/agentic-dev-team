"""signal_preflight reports a change-history signal only inside its 90-day window."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import signal_preflight
from _code_review_benchmark_test_helpers import commit_file_at, init_git_repo

DAY = 86400
NOW = 1_800_000_000.0
# Both change signals fire above 5 commits (3 fix commits) inside the 90-day
# window, so six recent fix commits trip them and a window past them does not.
COMMITS_PAST_THE_CHURN_LIMIT = 6
DAYS_BEFORE_NOW_OF_THE_NEWEST_COMMIT = 10


def _repo_with_fix_history(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    init_git_repo(repo)
    for index in range(COMMITS_PAST_THE_CHURN_LIMIT):
        commit_file_at(
            repo,
            "a.js",
            f"fix: change {index}\n",
            NOW - (DAYS_BEFORE_NOW_OF_THE_NEWEST_COMMIT + index) * DAY,
        )
    return repo


def test_a_file_edited_often_inside_the_window_fires_churn_and_fix_churn(
    tmp_path: Path,
) -> None:
    repo = _repo_with_fix_history(tmp_path)
    fired = signal_preflight.fired_signal_ids(repo, ["a.js"], NOW, tmp_path)
    assert fired == ["churn", "fix-churn"]


def test_the_same_history_fires_nothing_once_the_window_has_moved_past_it(
    tmp_path: Path,
) -> None:
    repo = _repo_with_fix_history(tmp_path)
    fired = signal_preflight.fired_signal_ids(repo, ["a.js"], NOW + 365 * DAY, tmp_path)
    assert fired == []


def test_report_lists_each_case_and_counts_those_that_fire_on_each_clock() -> None:
    rows = [
        {"bug_id": "1", "files": ["a.js"], "live": [], "as_of": ["churn"]},
        {
            "bug_id": "2",
            "files": [],
            "live": [],
            "as_of": [],
            "skipped": signal_preflight.NO_SOURCE_FILES_REASON,
        },
    ]
    assert signal_preflight.format_report(rows) == (
        "bug | files | live | as-of\n"
        "--- | --- | --- | ---\n"
        "1 | 1 | - | churn\n"
        "2 | 0 (no recognized source files) | - | -\n"
        "cases: 2; fire live: 0; fire as-of: 1"
    )


def _tagged_repo(tmp_path: Path) -> Path:
    """A repo whose `Bug-1` tag is a commit that touches `a.js` and `History.md`."""
    repo = tmp_path / "clone"
    init_git_repo(repo)
    commit_file_at(repo, "a.js", "one\n", NOW - 400 * DAY)
    for index in range(COMMITS_PAST_THE_CHURN_LIMIT):
        commit_file_at(repo, "a.js", f"fix: later {index}\n", NOW - (300 - index) * DAY)
    commit_file_at(repo, "History.md", "notes\n", NOW - 200 * DAY)
    subprocess.run(["git", "tag", "Bug-1"], cwd=repo, check=True)
    return repo


def _case() -> SimpleNamespace:
    return SimpleNamespace(bug_id="1", language="javascript")


def test_preflight_case_fires_the_signals_on_the_buggy_commits_clock_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = _tagged_repo(tmp_path)
    monkeypatch.setattr(
        signal_preflight.bugsjs_adapter,
        "ground_truth",
        lambda case, clone: [SimpleNamespace(file="a.js")],
    )
    row = signal_preflight.preflight_case(_case(), repo, tmp_path, NOW)
    assert row["files"] == ["a.js"]
    assert row["live"] == []
    assert row["as_of"] == ["churn", "fix-churn"]


def test_preflight_case_skips_a_case_whose_fix_touches_no_source_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = _tagged_repo(tmp_path)
    monkeypatch.setattr(
        signal_preflight.bugsjs_adapter,
        "ground_truth",
        lambda case, clone: [SimpleNamespace(file="History.md")],
    )
    row = signal_preflight.preflight_case(_case(), repo, tmp_path, NOW)
    assert row == {
        "bug_id": "1",
        "files": [],
        "live": [],
        "as_of": [],
        "skipped": signal_preflight.NO_SOURCE_FILES_REASON,
    }


def test_main_exits_2_when_the_project_has_no_cases(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(signal_preflight.bugsjs_adapter, "list_bugs", lambda *a: [])
    status = signal_preflight.main(["--dataset", "bugsjs", "--project", "Express"])
    assert status == 2
    assert "no cases found" in capsys.readouterr().err


def test_main_exits_2_when_the_project_has_no_repository_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    case = SimpleNamespace(bug_id="1", extra={})
    monkeypatch.setattr(signal_preflight.bugsjs_adapter, "list_bugs", lambda *a: [case])
    status = signal_preflight.main(["--dataset", "bugsjs", "--project", "Express"])
    assert status == 2
    assert "no repository url" in capsys.readouterr().err
