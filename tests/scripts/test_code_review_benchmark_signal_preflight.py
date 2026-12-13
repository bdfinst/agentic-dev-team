"""signal_preflight reports a change-history signal only inside its 90-day window."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import signal_preflight

DAY = 86400
NOW = 1_800_000_000.0


def _commit(repo: Path, subject: str, when: float) -> None:
    stamp = f"{int(when)} +0000"
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": stamp,
        "GIT_COMMITTER_DATE": stamp,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    (repo / "a.js").write_text(f"{subject}\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.js"], cwd=repo, check=True, env=env)
    subprocess.run(
        ["git", "commit", "-q", "-m", subject], cwd=repo, check=True, env=env
    )


def _repo_with_fix_history(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for index in range(6):
        _commit(repo, f"fix: change {index}", NOW - (10 + index) * DAY)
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


def test_report_counts_cases_that_fire_on_each_clock() -> None:
    rows = [
        {"bug_id": "1", "files": ["a.js"], "live": [], "as_of": ["churn"]},
        {"bug_id": "2", "files": ["b.js"], "live": [], "as_of": []},
    ]
    assert signal_preflight.format_report(rows).endswith(
        "cases: 2; fire live: 0; fire as-of: 1"
    )


def test_source_filter_keeps_only_the_languages_source_files() -> None:
    files = ["History.md", "lib/a.js", "lib/b.mjs", "package.json"]
    assert signal_preflight.runner.recognized_source_files(files, "javascript") == [
        "lib/a.js",
        "lib/b.mjs",
    ]


def test_source_filter_keeps_every_file_for_an_unmapped_language() -> None:
    files = ["a.rs", "README.md"]
    assert signal_preflight.runner.recognized_source_files(files, "rust") == files


def test_skip_check_still_skips_only_a_mapped_language_with_no_source() -> None:
    touches = signal_preflight.runner._touches_recognized_source
    assert touches(["History.md"], "javascript") is False
    assert touches(["lib/a.js"], "javascript") is True
    assert touches(["README.md"], "rust") is True
