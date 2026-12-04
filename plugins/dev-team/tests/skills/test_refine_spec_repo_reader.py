"""Tests for skills/refine-spec/scripts/repo_reader.py.

Runs against a temporary git repository. Covers which paths a repo citation may
read (tracked, regular, UTF-8, at most 1 MiB, inside the repository, symlinks
resolved before any check), that every failure is a reason rather than an
exception, and that the repository root is resolved only on first use.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import repo_reader
from repo_reader import GitRepoReader, RepoRead

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="the fixture repository needs symlinks and FIFOs",
)

OUTSIDE = "repo path outside the repository"
MIB = 1024 * 1024


@pytest.fixture(autouse=True)
def _isolated_git_config(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)


def _git(repo, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _write(repo, relative: str, data: str | bytes) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _write(root, "src/ids.py", "return uuid4().hex\n")
    _write(root, "-dash.py", "dash = 1\n")
    _write(root, "café/naïve.py", "nom = 'Zoë'\n")
    _write(root, "data/big.txt", b"x" * (2 * MIB))
    _write(root, "data/limit.txt", b"y" * MIB)
    _write(root, "data/over.txt", b"y" * (MIB + 1))
    _write(root, "data/latin1.txt", "café".encode("latin-1"))
    _write(root, "data/bom.txt", b"\xef\xbb\xbfhello bom\n")
    _write(root, "src/a1.py", "glob = 1\n")
    (root / "src" / "alias.py").symlink_to("ids.py")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret\n", encoding="utf-8")
    (root / "src" / "link-out.py").symlink_to(outside)
    _write(root, "notes/untracked-target.py", "hidden = 1\n")
    (root / "src" / "to-untracked.py").symlink_to("../notes/untracked-target.py")
    _git(root, "add", "--", "src/ids.py", "-dash.py", "café/naïve.py", "data")
    _git(root, "add", "--", "src/a1.py", "src/alias.py", "src/link-out.py")
    _git(root, "add", "--", "src/to-untracked.py")
    _write(root, "notes/untracked.py", "x = 1\n")
    _write(root, "src/a[1].py", "glob = 2\n")
    return root


def _read(repo, path) -> RepoRead:
    return GitRepoReader(repo)(path)


def test_a_tracked_file_reads_as_its_text(repo):
    assert _read(repo, "src/ids.py") == RepoRead("return uuid4().hex\n", None)


def test_a_tracked_symlink_to_a_tracked_file_inside_the_repository_reads_its_target(
    repo,
):
    assert _read(repo, "src/alias.py") == RepoRead("return uuid4().hex\n", None)


def test_a_path_that_starts_with_a_dash_is_a_path_not_an_option(repo):
    assert _read(repo, "-dash.py") == RepoRead("dash = 1\n", None)


def test_non_ascii_paths_and_text_round_trip(repo):
    assert _read(repo, "café/naïve.py") == RepoRead("nom = 'Zoë'\n", None)


def test_a_byte_order_mark_is_dropped(repo):
    assert _read(repo, "data/bom.txt") == RepoRead("hello bom\n", None)


def test_a_file_of_exactly_one_mebibyte_is_read(repo):
    assert _read(repo, "data/limit.txt").error is None


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("../outside.py", OUTSIDE),
        ("src/../../outside.py", OUTSIDE),
        ("/etc/passwd", OUTSIDE),
        ("C:/Windows/win.ini", OUTSIDE),
        ("c:file.txt", OUTSIDE),
        ("src\\ids.py", OUTSIDE),
        ("src/ids.py\0", OUTSIDE),
        ("src/link-out.py", OUTSIDE),
        ("src/missing.py", "repo file not found: src/missing.py"),
        ("notes/untracked.py", "repo file not tracked: notes/untracked.py"),
        ("src/to-untracked.py", "repo file not tracked: src/to-untracked.py"),
        ("src", "repo path is not a regular file: src"),
        ("data/big.txt", "repo file too large: data/big.txt"),
        ("data/over.txt", "repo file too large: data/over.txt"),
        ("data/latin1.txt", "repo file is not UTF-8 text: data/latin1.txt"),
        ("", "repo citation names no path"),
    ],
)
def test_a_path_the_repository_cannot_vouch_for_is_a_reason_not_an_exception(
    repo, path, reason
):
    assert _read(repo, path) == RepoRead(None, reason)


@pytest.mark.parametrize("path", [None, 3, ["src/ids.py"], {"a": 1}])
def test_a_path_that_is_not_text_is_refused(repo, path):
    assert _read(repo, path) == RepoRead(None, "repo citation names no path")


def test_a_path_with_glob_characters_is_matched_literally(repo):
    assert _read(repo, "src/a[1].py") == RepoRead(
        None, "repo file not tracked: src/a[1].py"
    )


def test_a_symlink_loop_is_a_not_found_reason(repo):
    (repo / "loop-a").symlink_to("loop-b")
    (repo / "loop-b").symlink_to("loop-a")

    assert _read(repo, "loop-a") == RepoRead(None, "repo file not found: loop-a")


def test_a_fifo_is_not_a_regular_file_and_is_never_opened(repo):
    os.mkfifo(repo / "pipe")

    assert _read(repo, "pipe") == RepoRead(
        None, "repo path is not a regular file: pipe"
    )


def test_a_path_that_stops_being_a_regular_file_after_the_checks_is_refused(
    repo, monkeypatch
):
    monkeypatch.setattr(repo_reader.Path, "is_file", lambda self: True)
    monkeypatch.setattr(GitRepoReader, "_is_tracked", lambda self, relative: True)

    assert _read(repo, "src") == RepoRead(None, "repo path is not a regular file: src")


def test_outside_a_repository_every_path_is_refused_with_one_reason(tmp_path):
    bare = tmp_path / "plain"
    bare.mkdir()
    (bare / "a.txt").write_text("a", encoding="utf-8")
    reader = GitRepoReader(bare)

    assert reader("a.txt") == RepoRead(None, "not inside a git repository")
    assert reader("../x") == RepoRead(None, OUTSIDE)


def test_the_repository_root_is_resolved_once_and_only_when_a_path_needs_it(
    repo, monkeypatch
):
    calls = []
    real_run = subprocess.run

    def counting_run(command, *args, **kwargs):
        calls.append(command)
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(repo_reader.subprocess, "run", counting_run)
    reader = GitRepoReader(repo)

    reader("../x")
    assert calls == []

    reader("src/ids.py")
    reader("-dash.py")
    rev_parse = [c for c in calls if "rev-parse" in c]
    assert len(rev_parse) == 1


def test_a_read_is_remembered_for_the_next_citation_of_the_same_path(repo):
    reader = GitRepoReader(repo)
    first = reader("src/ids.py")
    (repo / "src" / "ids.py").write_text("changed\n", encoding="utf-8")

    assert reader("src/ids.py") == first


def test_a_git_failure_is_a_reason_not_an_exception(repo, monkeypatch):
    def broken_run(*args, **kwargs):
        raise OSError("no git")

    monkeypatch.setattr(repo_reader.subprocess, "run", broken_run)

    assert _read(repo, "src/ids.py") == RepoRead(None, "not inside a git repository")
