"""signal_preflight reports a change-history signal only inside its 90-day window."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "evals" / "code-review-benchmark"
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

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


HISTORY_AGE_DAYS = 300  # the oldest fix commit; the newest is a few days younger


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "tag.gpgsign=false", *args], cwd=repo, check=True)


def _bug_repo(repo: Path, now: float, bugs: dict[str, str]) -> Path:
    """A project repo: six `fix:` commits to `a.js`, then one commit per bug
    touching the file named for it, tagged `Bug-<id>` (the dataset's fix tag).

    Every commit is older than 90 days before `now`, so the history fires the
    change signals as of a bug's parent commit and never on the live clock."""
    init_git_repo(repo)
    commit_file_at(repo, "a.js", "one\n", now - (HISTORY_AGE_DAYS + 100) * DAY)
    for index in range(COMMITS_PAST_THE_CHURN_LIMIT):
        commit_file_at(
            repo,
            "a.js",
            f"fix: later {index}\n",
            now - (HISTORY_AGE_DAYS - index) * DAY,
        )
    for offset, (bug_id, file) in enumerate(bugs.items(), start=10):
        commit_file_at(
            repo, file, f"fix: bug {bug_id}\n", now - (HISTORY_AGE_DAYS - offset) * DAY
        )
        _git(repo, "tag", f"Bug-{bug_id}")
    return repo


def _case(bug_id: str = "1") -> SimpleNamespace:
    return SimpleNamespace(bug_id=bug_id, language="javascript")


def test_preflight_case_fires_the_signals_on_the_buggy_commits_clock_only(
    tmp_path: Path,
) -> None:
    repo = _bug_repo(tmp_path / "clone", NOW, {"1": "a.js"})
    row = signal_preflight.preflight_case(_case(), repo, tmp_path, NOW)
    assert row["files"] == ["a.js"]
    assert row["live"] == []
    assert row["as_of"] == ["churn", "fix-churn"]


def test_preflight_case_skips_a_case_whose_fix_touches_no_source_file(
    tmp_path: Path,
) -> None:
    repo = _bug_repo(tmp_path / "clone", NOW, {"1": "History.md"})
    row = signal_preflight.preflight_case(_case(), repo, tmp_path, NOW)
    assert row == {
        "bug_id": "1",
        "files": [],
        "live": [],
        "as_of": [],
        "skipped": signal_preflight.NO_SOURCE_FILES_REASON,
    }


def test_preflight_case_skips_a_case_whose_fix_tag_is_missing(
    tmp_path: Path,
) -> None:
    repo = _bug_repo(tmp_path / "clone", NOW, {})
    row = signal_preflight.preflight_case(_case(), repo, tmp_path, NOW)
    assert row == {
        "bug_id": "1",
        "files": [],
        "live": [],
        "as_of": [],
        "skipped": signal_preflight.NO_HUNKS_REASON,
    }


def test_ensure_clone_reuses_an_existing_clone(tmp_path: Path) -> None:
    remote = _bug_repo(tmp_path / "remote", NOW, {"1": "a.js"})
    clone_dir = tmp_path / "clone"
    signal_preflight.ensure_clone(str(remote), clone_dir)
    remote.rename(tmp_path / "moved")  # a second clone could no longer succeed
    signal_preflight.ensure_clone(str(remote), clone_dir)
    assert (clone_dir / ".git").is_dir()


def test_a_failed_clone_leaves_no_directory_behind(tmp_path: Path) -> None:
    clone_dir = tmp_path / "clone"
    with pytest.raises(subprocess.CalledProcessError):
        signal_preflight.ensure_clone(str(tmp_path / "missing"), clone_dir)
    assert not clone_dir.exists()


def test_a_failed_clone_keeps_the_empty_directory_the_caller_supplied(
    tmp_path: Path,
) -> None:
    clone_dir = tmp_path / "mine"
    clone_dir.mkdir()
    with pytest.raises(subprocess.CalledProcessError):
        signal_preflight.ensure_clone(str(tmp_path / "missing"), clone_dir)
    assert list(clone_dir.iterdir()) == []


def test_removing_a_partial_clone_deletes_a_directory_the_clone_created(
    tmp_path: Path,
) -> None:
    clone_dir = tmp_path / "clone"
    (clone_dir / ".git" / "objects").mkdir(parents=True)
    signal_preflight._remove_partial_clone(clone_dir, should_keep_directory=False)
    assert not clone_dir.exists()


def test_removing_a_partial_clone_empties_but_keeps_a_supplied_directory(
    tmp_path: Path,
) -> None:
    clone_dir = tmp_path / "mine"
    (clone_dir / ".git" / "objects").mkdir(parents=True)
    (clone_dir / "stray.txt").write_text("x")
    outside = tmp_path / "outside.txt"
    outside.write_text("keep")
    (clone_dir / "link").symlink_to(outside)
    signal_preflight._remove_partial_clone(clone_dir, should_keep_directory=True)
    assert list(clone_dir.iterdir()) == []
    assert outside.read_text() == "keep"


def test_ensure_clone_refuses_a_non_empty_directory_that_is_not_a_clone(
    tmp_path: Path,
) -> None:
    clone_dir = tmp_path / "mine"
    clone_dir.mkdir()
    (clone_dir / "keep.txt").write_text("data")
    with pytest.raises(RuntimeError):
        signal_preflight.ensure_clone(str(tmp_path / "remote"), clone_dir)
    assert (clone_dir / "keep.txt").read_text() == "data"


def test_ensure_clone_refuses_a_path_that_is_a_file(tmp_path: Path) -> None:
    target = tmp_path / "file"
    target.write_text("data")
    with pytest.raises(RuntimeError):
        signal_preflight.ensure_clone(str(tmp_path / "remote"), target)
    assert target.read_text() == "data"


def _signals_dir(tmp_path: Path, source: str) -> Path:
    directory = tmp_path / "signals"
    directory.mkdir()
    (directory / "broken.py").write_text(source, encoding="utf-8")
    return directory


def test_fired_signal_ids_raises_when_a_signal_module_fails_to_load(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    directory = _signals_dir(tmp_path, "raise ImportError('boom')\n")
    monkeypatch.setenv("DEV_TEAM_TIER_SIGNALS_DIR", str(directory))
    with pytest.raises(RuntimeError, match="failed to load"):
        signal_preflight.fired_signal_ids(tmp_path, ["a.js"], NOW, tmp_path)


def test_fired_signal_ids_raises_when_a_signal_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = "def boom(ctx):\n    raise ValueError('boom')\n\nSIGNALS = [boom]\n"
    monkeypatch.setenv("DEV_TEAM_TIER_SIGNALS_DIR", str(_signals_dir(tmp_path, source)))
    with pytest.raises(RuntimeError, match="raised"):
        signal_preflight.fired_signal_ids(tmp_path, ["a.js"], NOW, tmp_path)


def _bugsjs_home(home: Path, repo_url: str, bug_ids: list[str]) -> Path:
    """A dataset checkout listing `bug_ids` for project Express at `repo_url`."""
    (home / "Projects" / "Express").mkdir(parents=True)
    (home / "Projects.csv").write_text(
        f"Name;Repository url\nExpress;{repo_url}\n", encoding="utf-8"
    )
    rows = "".join(f"{bug_id};Logic\n" for bug_id in bug_ids)
    (home / "Projects" / "Express" / "Express_bugs.csv").write_text(
        f"ID;Bug category\n{rows}", encoding="utf-8"
    )
    return home


def test_main_preflights_only_the_requested_bugs_and_prints_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = time.time()
    remote = _bug_repo(tmp_path / "remote", now, {"1": "History.md", "2": "a.js"})
    home = _bugsjs_home(tmp_path / "home", str(remote), ["1", "2"])
    argv = [
        "--dataset",
        "bugsjs",
        "--project",
        "Express",
        "--bug-ids",
        " 2 ",
        "--bugsjs-home",
        str(home),
        "--clone-dir",
        str(tmp_path / "clone"),
    ]
    assert signal_preflight.main(argv) == 0
    report = capsys.readouterr().out
    assert "2 | 1 | - | churn,fix-churn" in report
    assert "no recognized source files" not in report
    assert "cases: 1; fire live: 0; fire as-of: 1" in report


def test_main_exits_2_when_the_project_has_no_cases(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["--dataset", "bugsjs", "--project", "Express"]
    status = signal_preflight.main([*argv, "--bugsjs-home", str(tmp_path)])
    assert status == 2
    assert "no cases found" in capsys.readouterr().err


def test_main_exits_2_when_the_project_has_no_repository_url(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = _bugsjs_home(tmp_path / "home", "", ["1"])
    argv = ["--dataset", "bugsjs", "--project", "Express", "--bugsjs-home", str(home)]
    status = signal_preflight.main(argv)
    assert status == 2
    assert "no repository url" in capsys.readouterr().err
