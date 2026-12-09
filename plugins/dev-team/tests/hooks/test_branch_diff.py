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
