"""`branch_diff`: the branch-diff reader the PR gate, the lane and the roster
CLI share, exercised against a real temporary git repository."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
if str(_TESTS_LIB) not in sys.path:
    sys.path.insert(0, str(_TESTS_LIB))

import branch_diff  # type: ignore[import-not-found]
from hermetic import hermetic_git_env  # type: ignore[import-not-found]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """`main` holds `app.py`; `feature` changes it and adds `docs/note.md`."""
    env = hermetic_git_env(home=tmp_path)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
            cwd=tmp_path,
            env=env,
            check=True,
        )

    git("init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text("x = 1\n")
    git("add", "app.py")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "feature")
    (tmp_path / "app.py").write_text("x = 2\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "note.md").write_text("note\n")
    git("add", "app.py", "docs/note.md")
    git("commit", "-q", "-m", "change")
    return tmp_path


def test_read_branch_diff_lists_changed_and_added_files(repo: Path) -> None:
    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert diff.files == ["app.py", "docs/note.md"]
    assert diff.added == ["docs/note.md"]


def test_read_branch_diff_reads_the_numstat(repo: Path) -> None:
    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert diff.numstat.splitlines() == ["1\t1\tapp.py", "1\t0\tdocs/note.md"]


def test_read_branch_diff_returns_a_patch_hunk_for_a_changed_file(repo: Path) -> None:
    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert "diff --git a/app.py b/app.py" in diff.patch
    assert "-x = 1\n+x = 2\n" in diff.patch


def test_git_diff_runner_raises_oserror_on_a_non_zero_exit(repo: Path) -> None:
    run_diff = branch_diff.git_diff_runner(str(repo), ["no-such-ref...HEAD"])

    with pytest.raises(OSError, match="git diff --numstat"):
        run_diff(["--numstat"])


def _fake_git_diff(monkeypatch, behavior):
    """Replace the git child process `branch_diff` reaches through
    `git_safe_diff` (a timeout or launch failure cannot be caused for real at
    a chosen call); returns the kwargs each call received."""
    calls: list[dict] = []

    def fake(flags, **kwargs):
        calls.append({"flags": list(flags), **kwargs})
        if isinstance(behavior, BaseException):
            raise behavior
        return behavior

    monkeypatch.setattr(branch_diff.git_safe_diff, "run_safe_git_diff", fake)
    return calls


def test_a_non_zero_exit_raises_git_diff_error_with_the_argv_and_the_process(
    monkeypatch,
) -> None:
    completed = subprocess.CompletedProcess(
        ["git"], 128, stdout="", stderr="fatal: x\n"
    )
    _fake_git_diff(monkeypatch, completed)

    with pytest.raises(branch_diff.GitDiffError) as raised:
        branch_diff.git_diff_runner("/repo", ["main...HEAD"])(["--numstat"])

    assert raised.value.argv == ["git", "diff", "--numstat", "main...HEAD"]
    assert raised.value.completed is completed
    assert isinstance(raised.value, OSError)


def test_a_launch_failure_raises_git_diff_error_with_the_argv_and_its_own_message(
    monkeypatch,
) -> None:
    _fake_git_diff(monkeypatch, OSError("git vanished"))

    with pytest.raises(branch_diff.GitDiffError) as raised:
        branch_diff.git_diff_runner("/repo", ["main...HEAD"])(["--numstat"])

    assert raised.value.argv == ["git", "diff", "--numstat", "main...HEAD"]
    assert raised.value.completed is None
    assert str(raised.value) == "git vanished"


def test_a_timeout_reports_the_diff_argv_as_its_command(monkeypatch) -> None:
    _fake_git_diff(monkeypatch, subprocess.TimeoutExpired(["git", "-c", "x"], 5))

    with pytest.raises(subprocess.TimeoutExpired) as raised:
        branch_diff.git_diff_runner("/repo", ["main...HEAD"])(["--numstat"])

    assert raised.value.cmd == ["git", "diff", "--numstat", "main...HEAD"]


def test_the_runner_passes_the_default_timeout_and_no_pathspec(monkeypatch) -> None:
    calls = _fake_git_diff(
        monkeypatch, subprocess.CompletedProcess(["git"], 0, stdout="out", stderr="")
    )

    branch_diff.git_diff_runner("/repo", ["main...HEAD"])(["--numstat"])

    assert calls[0]["timeout"] == branch_diff.DIFF_TIMEOUT_SECONDS
    assert calls[0]["pathspec"] == ()
    assert calls[0]["config_overrides"] == branch_diff.DIFF_CONFIG_OVERRIDES


def test_the_runner_passes_a_caller_timeout_and_pathspec_through(monkeypatch) -> None:
    calls = _fake_git_diff(
        monkeypatch, subprocess.CompletedProcess(["git"], 0, stdout="out", stderr="")
    )

    branch_diff.git_diff_runner(
        "/repo", ["main...HEAD"], timeout=120, pathspec=[":(top,exclude)x.md"]
    )(["--numstat"])

    assert calls[0]["timeout"] == 120
    assert list(calls[0]["pathspec"]) == [":(top,exclude)x.md"]
