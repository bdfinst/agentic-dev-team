"""`branch_diff`: the branch-diff reader the PR gate, the lane and the roster
CLI share, exercised against a real temporary git repository."""

from __future__ import annotations

import os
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
import git_safe_diff  # type: ignore[import-not-found]
import pr_review_evidence  # type: ignore[import-not-found]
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


def test_a_non_zero_exit_raises_git_diff_error_with_the_argv_and_the_process(
    repo: Path,
) -> None:
    run_diff = branch_diff.git_diff_runner(str(repo), ["no-such-ref...HEAD"])

    with pytest.raises(branch_diff.GitDiffError, match="git diff --numstat") as raised:
        run_diff(["--numstat"])

    assert isinstance(raised.value, OSError)
    assert raised.value.argv == ["git", "diff", "--numstat", "no-such-ref...HEAD"]
    assert raised.value.completed.returncode != 0
    assert raised.value.completed.stderr


def _hanging_git(tmp_path: Path, monkeypatch) -> None:
    """Put a `git` executable that never answers first on PATH: a real child
    process, for a timeout that real git will not produce on demand."""
    shim_dir = tmp_path / "shim-bin"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    shim.write_text("#!/bin/sh\nexec /bin/sleep 30\n")
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim_dir}{os.pathsep}{os.environ['PATH']}")


def test_a_launch_failure_raises_git_diff_error_without_a_process(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(branch_diff.GitDiffError) as raised:
        branch_diff.git_diff_runner(str(tmp_path), ["main...HEAD"])(["--numstat"])

    assert raised.value.argv == ["git", "diff", "--numstat", "main...HEAD"]
    assert raised.value.completed is None
    assert isinstance(raised.value, OSError)


def test_a_timeout_reports_the_diff_argv_as_its_command(
    tmp_path: Path, monkeypatch
) -> None:
    _hanging_git(tmp_path, monkeypatch)

    with pytest.raises(subprocess.TimeoutExpired) as raised:
        branch_diff.git_diff_runner(str(tmp_path), ["main...HEAD"], timeout=0.2)(
            ["--numstat"]
        )

    assert raised.value.cmd == ["git", "diff", "--numstat", "main...HEAD"]
    assert raised.value.timeout == 0.2


def test_the_runner_pins_the_quote_path_setting(repo: Path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    (repo / "café.py").write_text("x = 1\n")
    _git(repo, "add", "café.py")
    _git(repo, "commit", "-q", "-m", "non-ascii name")

    names = branch_diff.git_diff_runner(str(repo), ["main...HEAD"])(["--name-only"])

    assert "café.py\n" in names


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo,
        env=hermetic_git_env(home=repo),
        check=True,
    )


def _read(repo: Path) -> branch_diff.BranchDiff:
    return branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )


def test_a_binary_is_listed_like_any_other_file_and_its_bytes_stay_out_of_the_patch(
    repo: Path,
) -> None:
    (repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00PIXELS")
    _git(repo, "add", "logo.png")
    _git(repo, "commit", "-q", "-m", "binary")

    diff = _read(repo)
    # Shown by `pytest -rP`, so a reader of the output sees the real diff.
    print(f"files: {diff.files}")
    print(f"added: {diff.added}")
    print(f"numstat: {diff.numstat!r}")
    print(f"patch:\n{diff.patch}")

    assert "logo.png" in diff.files
    assert "logo.png" in diff.added
    assert "-\t-\tlogo.png" in diff.numstat.splitlines()
    assert "Binary files /dev/null and b/logo.png differ" in diff.patch
    assert "PIXELS" not in diff.patch


def test_a_text_file_that_is_not_utf8_is_read_into_the_patch(repo: Path) -> None:
    (repo / "latin1.py").write_bytes(b"# caf\xe9\n")
    _git(repo, "add", "latin1.py")
    _git(repo, "commit", "-q", "-m", "latin-1 text")

    assert "+# caf\ufffd\n" in _read(repo).patch


def test_a_path_that_is_not_utf8_fails_closed_instead_of_reading_a_mangled_name(
    repo: Path,
) -> None:
    """A lossy decode of a name would list a path git cannot match. The name is added to the index
    directly: a macOS filesystem refuses to hold such a file."""
    env = hermetic_git_env(home=repo)
    blob = (
        subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=repo,
            env=env,
            input=b"x\n",
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )
    subprocess.run(
        [
            "git",
            "update-index",
            "--add",
            "--cacheinfo",
            f"100644,{blob},".encode() + b"caf\xe9.txt",
        ],
        cwd=repo,
        env=env,
        check=True,
    )
    _git(repo, "commit", "-q", "-m", "latin-1 name")

    with pytest.raises(
        branch_diff.GitDiffError, match="listed a file name that is not UTF-8 text"
    ) as raised:
        _read(repo)

    assert raised.value.completed is None
    assert "codec can't decode" in str(raised.value)


# `core.quotePath=false` still leaves `"`, `\\` and a tab C-quoted in line
# output, so each read is NUL-separated and a path is never quoted.
_AWKWARD_NAMES = ['a"b.py', "a\\b.py", "tab\tname.py"]


@pytest.mark.parametrize("name", _AWKWARD_NAMES, ids=["quote", "backslash", "tab"])
def test_a_file_with_an_awkward_name_is_listed_by_its_real_name(
    repo: Path, name: str
) -> None:
    (repo / name).write_text("x = 1\n")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", "awkward name")

    diff = _read(repo)

    assert name in diff.files
    assert name in diff.added
    assert f"1\t0\t{name}" in diff.numstat.splitlines()


def test_the_diff_reads_file_names_as_utf_8_whatever_the_locale(
    repo: Path, tmp_path: Path
) -> None:
    (repo / "café.py").write_text("x = 1\n")
    _git(repo, "add", "café.py")
    _git(repo, "commit", "-q", "-m", "non-ascii name")
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); import branch_diff; "
        "d = branch_diff.read_branch_diff("
        "branch_diff.git_diff_runner(sys.argv[2], ['main...HEAD'])); "
        "print('|'.join(d.files))"
    )
    env = {
        **hermetic_git_env(home=tmp_path),
        "LC_ALL": "C",
        "PYTHONUTF8": "0",
        "PYTHONCOERCECLOCALE": "0",
        "PYTHONIOENCODING": "utf-8",
    }

    done = subprocess.run(
        [sys.executable, "-c", script, str(_LIB_DIR), str(repo)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert done.stdout.strip() == "app.py|café.py|docs/note.md", done.stderr


def test_preparing_the_gate_resolves_the_gate_file_without_creating_anything(
    repo: Path,
) -> None:
    prepared = pr_review_evidence.prepare_gate(str(repo))

    assert prepared is not None
    assert prepared.gate_file == repo / ".claude" / "memory" / ".pr-review-passed"
    assert not (repo / ".claude").exists()
    assert prepared.diff.files == ["app.py", "docs/note.md"]


# -- git_safe_diff.git_stdout ------------------------------------------------


def test_git_stdout_returns_the_output_of_a_successful_call(repo: Path) -> None:
    assert (
        git_safe_diff.git_stdout(
            repo, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=30
        )
        == "feature\n"
    )


def test_git_stdout_is_none_for_a_non_zero_exit(repo: Path) -> None:
    assert (
        git_safe_diff.git_stdout(repo, ["rev-parse", "no-such-ref"], timeout=30) is None
    )


def test_git_stdout_is_none_when_git_does_not_answer_in_time(
    tmp_path: Path, monkeypatch
) -> None:
    _hanging_git(tmp_path, monkeypatch)

    assert git_safe_diff.git_stdout(tmp_path, ["status"], timeout=0.2) is None


def test_git_stdout_is_none_for_output_that_is_not_utf8(repo: Path) -> None:
    (repo / "latin1.txt").write_bytes(b"caf\xe9\n")
    _git(repo, "add", "latin1.txt")
    _git(repo, "commit", "-q", "-m", "latin1")

    assert (
        git_safe_diff.git_stdout(repo, ["show", "HEAD:latin1.txt"], timeout=30) is None
    )


def test_git_stdout_is_none_when_git_cannot_be_launched(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    assert git_safe_diff.git_stdout(tmp_path, ["status"], timeout=30) is None


def test_git_stdout_reads_utf8_whatever_the_locale_is(repo: Path) -> None:
    (repo / "utf8.txt").write_bytes("café\n".encode())
    _git(repo, "add", "utf8.txt")
    _git(repo, "commit", "-q", "-m", "utf8")

    # A child process, because Python picks its locale encoding at startup.
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import git_safe_diff\n"
                "args = ['show', 'HEAD:utf8.txt']\n"
                "print(ascii(git_safe_diff.git_stdout('.', args, timeout=30)))"
            ),
        ],
        cwd=repo,
        env={
            **hermetic_git_env(home=repo),
            "PYTHONPATH": str(_LIB_DIR),
            "PYTHONUTF8": "0",
            "PYTHONCOERCECLOCALE": "0",
            "LC_ALL": "C",
        },
        capture_output=True,
        text=True,
        check=True,
    )

    assert done.stdout == "'caf\\xe9\\n'\n"
