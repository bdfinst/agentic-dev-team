"""signal_preflight reports a change-history signal only inside its 90-day window."""

from __future__ import annotations

import subprocess
import sys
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


def _tagged_repo(tmp_path: Path) -> Path:
    """A repo whose `Bug-1` tag is a commit that touches `a.js` and `History.md`."""
    repo = tmp_path / "clone"
    init_git_repo(repo)
    commit_file_at(repo, "a.js", "one\n", NOW - 400 * DAY)
    for index in range(COMMITS_PAST_THE_CHURN_LIMIT):
        commit_file_at(repo, "a.js", f"fix: later {index}\n", NOW - (300 - index) * DAY)
    commit_file_at(repo, "History.md", "notes\n", NOW - 200 * DAY)
    subprocess.run(
        ["git", "-c", "tag.gpgsign=false", "tag", "Bug-1"], cwd=repo, check=True
    )
    return repo


def _case() -> SimpleNamespace:
    return SimpleNamespace(bug_id="1", language="javascript")


def test_preflight_case_fires_the_signals_on_the_buggy_commits_clock_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = _tagged_repo(tmp_path)
    # double-waiver: B1 — reads the BugsJS dataset checkout and its git history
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
    # double-waiver: B1 — reads the BugsJS dataset checkout and its git history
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


def test_preflight_case_skips_a_case_with_no_ground_truth_hunks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # double-waiver: B1 — reads the BugsJS dataset checkout and its git history
    monkeypatch.setattr(
        signal_preflight.bugsjs_adapter, "ground_truth", lambda case, clone: []
    )
    row = signal_preflight.preflight_case(_case(), tmp_path, tmp_path, NOW)
    assert row == {
        "bug_id": "1",
        "files": [],
        "live": [],
        "as_of": [],
        "skipped": signal_preflight.NO_HUNKS_REASON,
    }


def test_ensure_clone_makes_no_git_call_for_an_existing_clone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "clone" / ".git").mkdir(parents=True)
    calls: list[tuple[object, ...]] = []
    # double-waiver: B1 — git clone talks to the network
    monkeypatch.setattr(
        signal_preflight.runner, "git_stdout", lambda *args, **kw: calls.append(args)
    )
    signal_preflight.ensure_clone("https://example.invalid/x.git", tmp_path / "clone")
    assert calls == []


def test_a_failed_clone_leaves_no_partial_clone_behind(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clone_dir = tmp_path / "clone"

    def killed_clone(cwd: Path, *args: str, **kwargs: object) -> str:
        (clone_dir / ".git").mkdir(parents=True)
        raise subprocess.TimeoutExpired("git", 1)

    # double-waiver: B1 — git clone talks to the network
    monkeypatch.setattr(signal_preflight.runner, "git_stdout", killed_clone)
    with pytest.raises(subprocess.TimeoutExpired):
        signal_preflight.ensure_clone("https://example.invalid/x.git", clone_dir)
    assert not clone_dir.exists()


def test_a_failed_clone_keeps_the_empty_directory_the_caller_supplied(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clone_dir = tmp_path / "mine"
    clone_dir.mkdir()

    def killed_clone(cwd: Path, *args: str, **kwargs: object) -> str:
        (clone_dir / ".git").mkdir()
        raise subprocess.TimeoutExpired("git", 1)

    # double-waiver: B1 — git clone talks to the network
    monkeypatch.setattr(signal_preflight.runner, "git_stdout", killed_clone)
    with pytest.raises(subprocess.TimeoutExpired):
        signal_preflight.ensure_clone("https://example.invalid/x.git", clone_dir)
    assert clone_dir.is_dir()
    assert list(clone_dir.iterdir()) == []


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


def test_main_preflights_only_the_requested_bugs_and_prints_the_report(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = [
        SimpleNamespace(bug_id=bug, extra={"repo_url": "https://example.invalid/x.git"})
        for bug in ("1", "2")
    ]
    # double-waiver: B1 — reads the BugsJS dataset checkout
    monkeypatch.setattr(
        signal_preflight.bugsjs_adapter, "list_bugs", lambda project, home: cases
    )
    cloned: list[Path] = []
    # double-waiver: B1 — ensure_clone clones a project over the network
    monkeypatch.setattr(
        signal_preflight,
        "ensure_clone",
        lambda url, clone_dir: cloned.append(clone_dir),
    )
    # double-waiver: B3 — preflight_case checks out a full project history per case
    monkeypatch.setattr(
        signal_preflight,
        "preflight_case",
        lambda case, clone_dir, evidence, now: {
            "bug_id": case.bug_id,
            "files": ["a.js"],
            "live": [],
            "as_of": ["churn"],
        },
    )
    clone_dir = tmp_path / "clone"
    argv = ["--dataset", "bugsjs", "--project", "Express", "--bug-ids", " 2 "]
    assert signal_preflight.main([*argv, "--clone-dir", str(clone_dir)]) == 0
    assert cloned == [clone_dir]
    report = capsys.readouterr().out
    assert "2 | 1 | - | churn" in report
    assert "1 | 1" not in report


def test_ensure_clone_refuses_a_non_empty_directory_that_is_not_a_clone(
    tmp_path: Path,
) -> None:
    clone_dir = tmp_path / "mine"
    clone_dir.mkdir()
    (clone_dir / "keep.txt").write_text("data")
    with pytest.raises(RuntimeError):
        signal_preflight.ensure_clone("https://example.invalid/x.git", clone_dir)
    assert (clone_dir / "keep.txt").read_text() == "data"


def test_main_exits_2_when_the_project_has_no_cases(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # double-waiver: B1 — reads the BugsJS dataset checkout
    monkeypatch.setattr(signal_preflight.bugsjs_adapter, "list_bugs", lambda *a: [])
    status = signal_preflight.main(["--dataset", "bugsjs", "--project", "Express"])
    assert status == 2
    assert "no cases found" in capsys.readouterr().err


def test_main_exits_2_when_the_project_has_no_repository_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    case = SimpleNamespace(bug_id="1", extra={})
    # double-waiver: B1 — reads the BugsJS dataset checkout
    monkeypatch.setattr(signal_preflight.bugsjs_adapter, "list_bugs", lambda *a: [case])
    status = signal_preflight.main(["--dataset", "bugsjs", "--project", "Express"])
    assert status == 2
    assert "no repository url" in capsys.readouterr().err
