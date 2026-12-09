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


# -- The binary cap ---------------------------------------------------------

_MIB = 1_048_576
_BIG = "big.bin"


def _bytes(size: int) -> bytes:
    """A binary payload of exactly `size` bytes (a NUL byte marks it binary)."""
    return b"\x00" * size


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo,
        env=hermetic_git_env(home=repo),
        check=True,
    )


def _binary_branch(repo: Path, before: int | None, after: int | None) -> Path:
    """`main` holds `app.py` and, when `before` is a size, `big.bin`; `feature`
    changes `app.py` and takes `big.bin` to `after` bytes (`None`: deleted)."""
    _git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text("x = 1\n")
    _git(repo, "add", "app.py")
    if before is not None:
        (repo / _BIG).write_bytes(_bytes(before))
        _git(repo, "add", _BIG)
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "feature")
    (repo / "app.py").write_text("x = 2\n")
    if after is None:
        _git(repo, "rm", "-q", _BIG)
    else:
        (repo / _BIG).write_bytes(_bytes(after))
        _git(repo, "add", _BIG)
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-q", "-m", "change")
    return repo


def _read(repo: Path) -> branch_diff.BranchDiff:
    return branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )


@pytest.mark.parametrize(
    ("before", "after", "omitted"),
    [
        pytest.param(None, _MIB, False, id="added-at-the-cap"),
        pytest.param(None, _MIB + 1, True, id="added-over-the-cap"),
        pytest.param(2 * _MIB, None, True, id="deleted-from-2-mib"),
        pytest.param(_MIB + 1, 1024, True, id="shrinks-from-over-the-cap"),
        pytest.param(_MIB, None, False, id="deleted-from-the-cap"),
        pytest.param(2 * _MIB, 2 * _MIB + 1, True, id="grows-from-2-mib"),
    ],
)
def test_the_binary_cap_applies_to_either_side_at_1048576_bytes(
    tmp_path: Path, before: int | None, after: int | None, omitted: bool
) -> None:
    diff = _read(_binary_branch(tmp_path, before, after))

    assert (_BIG in diff.patch) is not omitted
    assert diff.omitted_binaries == ((_BIG,) if omitted else ())
    assert "diff --git a/app.py b/app.py" in diff.patch


def test_an_omitted_binary_stays_in_the_file_lists_and_the_numstat(
    tmp_path: Path,
) -> None:
    repo = _binary_branch(tmp_path, None, _MIB + 1)

    diff = _read(repo)

    assert diff.files == ["app.py", _BIG]
    assert diff.added == [_BIG]
    assert f"-\t-\t{_BIG}" in diff.numstat.splitlines()


def test_a_binary_with_a_literal_glob_character_in_its_name_is_omitted_by_name(
    tmp_path: Path,
) -> None:
    repo = _binary_branch(tmp_path, None, _MIB)
    (repo / "[a-z].bin").write_bytes(_bytes(_MIB + 1))
    _git(repo, "--literal-pathspecs", "add", "[a-z].bin")
    _git(repo, "commit", "-q", "-m", "glob name")
    # `big.bin` is within the cap; the glob-named file is not.
    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert diff.omitted_binaries == ("[a-z].bin",)
    assert _BIG in diff.patch


def test_a_failed_size_probe_omits_every_binary(tmp_path: Path, monkeypatch) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    monkeypatch.setattr(branch_diff._GitDiffRunner, "blob_sizes", lambda *a: None)

    diff = _read(repo)

    assert diff.omitted_binaries == (_BIG,)
    assert _BIG not in diff.patch
    assert _BIG in diff.files


def test_a_runner_that_cannot_measure_blobs_omits_every_binary() -> None:
    calls: list[list[str]] = []

    def run_diff(flags: list[str], pathspec=()) -> str:
        calls.append(list(flags))
        if "--name-status" in flags:
            return "A\tx.bin\n"
        if "--numstat" in flags:
            return "-\t-\tx.bin\n"
        return ""

    diff = branch_diff.read_branch_diff(run_diff)

    assert diff.omitted_binaries == ("x.bin",)


def test_a_working_tree_post_image_is_measured_on_disk(tmp_path: Path) -> None:
    repo = _binary_branch(tmp_path, 1024, 1024)
    (repo / _BIG).write_bytes(_bytes(_MIB + 1))
    working_tree = branch_diff.git_diff_runner(str(repo), [None])

    diff = branch_diff.read_branch_diff(working_tree)

    assert diff.omitted_binaries == (_BIG,)


def test_a_working_tree_post_image_at_the_cap_is_read(tmp_path: Path) -> None:
    repo = _binary_branch(tmp_path, 1024, 1024)
    (repo / _BIG).write_bytes(_bytes(_MIB))
    working_tree = branch_diff.git_diff_runner(str(repo), [None])

    diff = branch_diff.read_branch_diff(working_tree)

    assert diff.omitted_binaries == ()
    assert _BIG in diff.patch


def test_the_size_probe_batches_every_blob_into_one_git_call(
    tmp_path: Path, monkeypatch
) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    (repo / "second.bin").write_bytes(_bytes(2048))
    _git(repo, "add", "second.bin")
    _git(repo, "commit", "-q", "-m", "second")
    probes: list[list[str]] = []
    real = branch_diff._GitDiffRunner.blob_sizes

    def spy(self, blob_ids):
        probes.append(list(blob_ids))
        return real(self, blob_ids)

    monkeypatch.setattr(branch_diff._GitDiffRunner, "blob_sizes", spy)

    diff = _read(repo)

    assert len(probes) == 1 and len(probes[0]) == 2
    assert diff.omitted_binaries == ()


def test_a_diff_with_no_binary_never_probes_blob_sizes(repo: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        branch_diff._GitDiffRunner,
        "blob_sizes",
        lambda *a: pytest.fail("probed blob sizes without a binary"),
    )

    assert _read(repo).omitted_binaries == ()
