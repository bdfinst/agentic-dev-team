"""Tests for scripts/web_prototype_worktree.py (the /web-prototype worktree script).

Every test builds real git repositories in a temporary directory and runs the
script as a subprocess, the way the skill runs it.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
# importlib import mode does not put this directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import web_prototype_server as wps
import web_prototype_worktree as wpw
from git_fixtures import commit as _commit
from git_fixtures import git as _git
from git_fixtures import init as _init
from git_fixtures import isolate_git
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

SCRIPT = SCRIPTS_DIR / "web_prototype_worktree.py"

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("win"), reason="the worktree script is POSIX only"
)


@pytest.fixture(autouse=True)
def _hermetic_git(monkeypatch, tmp_path):
    isolate_git(monkeypatch, [tmp_path.parent])


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A main checkout `app` with one commit on `main`."""
    root = tmp_path / "app"
    root.mkdir()
    _init(root)
    _commit(root, "seed.txt", "chore: seed")
    return root


@pytest.fixture
def sleeper():
    """A live process in its own group, ended after the test."""
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    yield process
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=10)


@pytest.fixture
def orphaned_group():
    """A process group whose leader has exited and been reaped while a member
    still runs: the recorded state of a server that left workers behind."""
    leader = subprocess.Popen(
        ["sh", "-c", "sleep 60 >/dev/null 2>&1 & exit 0"], start_new_session=True
    )
    try:
        started = _start_epoch(leader.pid)
        leader.wait(timeout=10)
        yield {
            "pid": leader.pid,
            "port": 1,
            "url": "http://127.0.0.1:1",
            "start_epoch": started,
        }
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(leader.pid, signal.SIGKILL)


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=dict(os.environ),
        check=False,
        timeout=60,
    )


def ok(cwd: Path, *args: str) -> dict:
    result = run(cwd, *args)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    return json.loads(result.stdout)


def refused(cwd: Path, *args: str) -> str:
    result = run(cwd, *args)
    assert result.returncode == 1, result.stdout
    assert result.stdout == ""
    return result.stderr


def branches(root: Path) -> list[str]:
    return _git(root, "branch", "--format=%(refname:short)").split()


def target(root: Path, name: str) -> Path:
    return root.parent / f"{root.name}-proto-{name}"


def worktree_list(root: Path) -> str:
    return _git(root, "worktree", "list", "--porcelain")


def message_lines(message: str) -> list[str]:
    """The file lines of a refusal message, after its first line."""
    return [line.strip() for line in message.splitlines()[1:]]


def _git_at_least(major: int, minor: int) -> bool:
    found = subprocess.run(
        ["git", "--version"], capture_output=True, text=True, check=True
    ).stdout.split()[2]
    return tuple(int(part) for part in found.split(".")[:2]) >= (major, minor)


def _start_rebase(worktree: Path) -> None:
    """Leave `worktree` detached by a rebase stopped at an `exec false`, with a
    clean tree."""
    _commit(worktree, "page.txt", "proto: page")
    result = subprocess.run(
        ["git", "rebase", "--force-rebase", "--exec", "false", "HEAD~1"],
        cwd=worktree,
        capture_output=True,
        text=True,
        env=hermetic_git_env(),
        check=False,
    )
    assert result.returncode != 0, "the rebase should stop at the exec"
    assert _git(worktree, "status", "--porcelain") == ""


def _start_bisect(worktree: Path) -> None:
    """Leave `worktree` detached by a bisect over three new commits."""
    for index in range(3):
        _commit(worktree, f"p{index}.txt", f"proto: {index}")
    _git(worktree, "bisect", "start", "HEAD", "HEAD~3")


# --- create --------------------------------------------------------------------


class TestCreate:
    def test_adds_the_branch_from_the_default_branch_and_leaves_main_alone(
        self, repo: Path
    ):
        _git(repo, "switch", "-q", "-c", "feature/x")
        _commit(repo, "feature.txt", "feat: x")
        (repo / "seed.txt").write_text("edited\n")
        (repo / "scratch.txt").write_text("new\n")
        before = (
            _git(repo, "status", "--porcelain"),
            _git(repo, "branch", "--show-current"),
        )

        report = ok(repo, "create", "login")

        path = target(repo, "login")
        assert report["state"] == "new"
        assert report["base"] == "main"
        assert Path(report["path"]) == path
        assert path.is_absolute()
        assert _git(path, "branch", "--show-current") == "proto/login"
        assert _git(path, "rev-parse", "HEAD") == _git(repo, "rev-parse", "main")
        assert not (path / "feature.txt").exists()
        assert _git(path, "status", "--porcelain") == ""
        assert not (path / "scratch.txt").exists()
        assert (path / "seed.txt").read_text() == "work\n"
        assert _git(repo, "stash", "list") == ""
        assert (
            _git(repo, "status", "--porcelain"),
            _git(repo, "branch", "--show-current"),
        ) == before

    def test_never_fetches(self, repo: Path, tmp_path: Path, monkeypatch):
        remote = tmp_path / "remote.git"
        _git(tmp_path, "clone", "-q", "--bare", str(repo), str(remote))
        _git(repo, "remote", "add", "origin", str(remote))
        _git(repo, "fetch", "-q", "origin")
        _commit(repo, "local.txt", "chore: ahead of origin")
        _git(repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
        marker = _git_wrapper(
            tmp_path, monkeypatch, '*" fetch "*|*" pull "*|*" ls-remote "*', "exit 1"
        )

        ok(repo, "create", "login")

        assert not marker.exists()
        assert _git(target(repo, "login"), "rev-parse", "HEAD") == _git(
            repo, "rev-parse", "main"
        )

    def test_runs_from_a_subdirectory_and_from_another_worktree(self, repo: Path):
        (repo / "src").mkdir()
        ok(repo / "src", "create", "login")
        report = ok(target(repo, "login"), "create", "cart")
        assert Path(report["path"]) == target(repo, "cart")

    def test_reports_the_install_state_of_the_new_worktree(self, repo: Path):
        assert ok(repo, "create", "login")["install"] == "not run"

    def test_repo_option_names_the_repository(self, repo: Path, tmp_path: Path):
        outside = tmp_path / "outside"
        outside.mkdir()
        assert ok(outside, "status", "login", "--repo", str(repo))["state"] == "new"
        ok(outside, "create", "login", "--repo", str(repo / "."))
        assert (
            ok(outside, "list", "--repo", str(repo))["prototypes"][0]["name"] == "login"
        )


class TestHelpAndUsage:
    def test_help_prints_usage_on_stdout(self, repo: Path):
        result = run(repo, "-h")
        assert (result.returncode, result.stderr) == (0, "")
        assert "usage" in result.stdout
        for command in ("status", "create", "where", "list", "remove"):
            assert command in result.stdout


class TestBareRepository:
    def test_is_refused_and_nothing_is_created(self, tmp_path: Path):
        bare = tmp_path / "bare.git"
        _git(tmp_path, "init", "-q", "--bare", str(bare))
        before = sorted(p.name for p in tmp_path.iterdir())

        for args in (("list",), ("create", "x")):
            assert "bare main repository" in refused(bare, *args)

        assert sorted(p.name for p in tmp_path.iterdir()) == before
        assert not (bare / "web-prototype").exists()


class TestDefaultBranch:
    def test_origin_head_names_the_default_branch(self, repo: Path, tmp_path: Path):
        _git(repo, "switch", "-q", "-c", "trunk")
        _commit(repo, "trunk.txt", "chore: trunk")
        _git(repo, "switch", "-q", "main")
        _git(repo, "update-ref", "refs/remotes/origin/trunk", "trunk")
        _git(
            repo,
            "symbolic-ref",
            "refs/remotes/origin/HEAD",
            "refs/remotes/origin/trunk",
        )

        report = ok(repo, "create", "login")

        assert report["base"] == "trunk"
        assert (target(repo, "login") / "trunk.txt").exists()

    def test_a_dangling_origin_head_falls_back_to_main(self, repo: Path):
        _git(repo, "update-ref", "refs/remotes/origin/gone", "main")
        _git(
            repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/gone"
        )
        _git(repo, "update-ref", "-d", "refs/remotes/origin/gone")

        assert ok(repo, "create", "login")["base"] == "main"

    def test_main_wins_over_master(self, repo: Path):
        _git(repo, "switch", "-q", "-c", "master")
        _commit(repo, "master.txt", "chore: master")

        assert ok(repo, "create", "login")["base"] == "main"
        assert not (target(repo, "login") / "master.txt").exists()

    def test_master_when_there_is_no_main(self, tmp_path: Path):
        root = tmp_path / "old"
        root.mkdir()
        _init(root, branch="master")
        _commit(root, "seed.txt", "chore: seed")
        assert ok(root, "create", "login")["base"] == "master"

    def test_no_default_branch_creates_nothing(self, tmp_path: Path):
        root = tmp_path / "odd"
        root.mkdir()
        _init(root, branch="develop")
        _commit(root, "seed.txt", "chore: seed")

        message = refused(root, "create", "login")

        assert "no local default branch" in message
        assert "proto/login" not in branches(root)
        assert not target(root, "login").exists()


class TestNameValidation:
    @pytest.mark.parametrize(
        ("name", "suggestion"),
        [
            ("Login_Page", '"login-page"'),
            ("-a", '"a"'),
            ("a--b", '"a-b"'),
            ("a-", '"a"'),
            ("x/y", '"x-y"'),
            ("../evil", '"evil"'),
        ],
    )
    def test_a_refused_name_suggests_one_and_creates_nothing(
        self, repo: Path, name: str, suggestion: str
    ):
        message = refused(repo, "create", "--", name)

        assert "invalid prototype name" in message
        assert f"try {suggestion}" in message
        assert branches(repo) == ["main"]
        assert sorted(p.name for p in repo.parent.iterdir()) == ["app"]

    @pytest.mark.parametrize("name", ["", "--"])
    def test_a_name_with_nothing_to_keep_suggests_nothing(self, repo: Path, name: str):
        message = refused(repo, "create", "--", name)

        assert "invalid prototype name" in message
        assert "; try " not in message
        assert branches(repo) == ["main"]

    @pytest.mark.parametrize("command", ["status", "remove"])
    def test_other_commands_refuse_bad_names_too(self, repo: Path, command: str):
        assert "invalid prototype name" in refused(repo, command, "../evil")
        assert sorted(p.name for p in repo.parent.iterdir()) == ["app"]

    def test_a_name_over_the_limit_is_refused(self, repo: Path):
        message = refused(repo, "status", "a" * 65)
        assert message.startswith("web-prototype worktree: invalid prototype name")
        assert "at most 64 characters" in message

    def test_a_name_at_the_limit_is_created(self, repo: Path):
        assert ok(repo, "create", "a" * 64)["state"] == "new"

    def test_a_name_may_start_with_a_digit(self, repo: Path):
        assert ok(repo, "create", "2fa")["branch"] == "proto/2fa"


class TestWindows:
    def test_creates_nothing_and_says_not_supported_yet(
        self, repo: Path, monkeypatch, capsys
    ):
        monkeypatch.chdir(repo)
        code = wpw.main(["create", "login"], platform="win32")
        captured = capsys.readouterr()
        assert code == 1
        assert "not supported yet" in captured.err
        assert captured.out == ""
        assert "proto/login" not in branches(repo)
        assert not target(repo, "login").exists()

    @pytest.mark.parametrize(
        "argv", [["status", "login"], ["where"], ["list"], ["remove", "x"], ["bogus"]]
    )
    def test_every_command_stops_before_reading_anything(
        self, tmp_path: Path, monkeypatch, capsys, argv: list[str]
    ):
        monkeypatch.chdir(tmp_path)  # not a repository: reading it would fail
        assert wpw.main(argv, platform="win32") == 1
        assert "not supported yet" in capsys.readouterr().err


# --- resume states ---------------------------------------------------------------


def _write_install_marker(worktree: Path, state: str) -> None:
    """Record an install result through the dev-server script itself: an
    install with no lockfile completes at once, and one whose package manager
    fails leaves the marker incomplete."""
    if state == "incomplete":
        (worktree / "package-lock.json").write_text("{}\n")
        _git(worktree, "add", "package-lock.json")
        _git(worktree, "commit", "-q", "-m", "lockfile")
    rt = wps.Runtime(run_install=lambda command, cwd: (1, "install failed\n"))
    wps.install_dependencies(worktree, rt, io.StringIO(), io.StringIO())
    assert wpw.install_status(worktree) == state


def _occupy_with_a_dir(repo: Path, path: Path) -> None:
    path.mkdir()
    (path / "notes.txt").write_text("mine\n")


def _occupy_with_a_file(repo: Path, path: Path) -> None:
    path.write_text("mine\n")


def _occupy_with_an_empty_dir(repo: Path, path: Path) -> None:
    path.mkdir()


def _occupy_with_another_worktree(repo: Path, path: Path) -> None:
    _git(repo, "worktree", "add", "-q", "-b", "issue-12", str(path))


def _occupy_with_a_dangling_symlink(repo: Path, path: Path) -> None:
    path.symlink_to(path.parent / "nowhere")


def _snapshot(path: Path) -> object:
    """What is at `path`: a link target, a file's text, or a directory's
    entries with their text (`.git` left out)."""
    if path.is_symlink():
        return ("link", os.readlink(path))
    if path.is_file():
        return ("file", path.read_text())
    return (
        "dir",
        sorted((p.name, p.read_text()) for p in path.iterdir() if p.name != ".git"),
    )


class TestStatusStates:
    def test_an_unused_name_reports_new_and_changes_nothing(self, repo: Path):
        before = worktree_list(repo)
        assert ok(repo, "status", "login") == {
            "name": "login",
            "branch": "proto/login",
            "path": str(target(repo, "login")),
            "state": "new",
            "base": "main",
        }
        assert branches(repo) == ["main"]
        assert not target(repo, "login").exists()
        assert worktree_list(repo) == before

    def test_install_never_ran(self, repo: Path):
        ok(repo, "create", "login")
        assert ok(repo, "status", "login")["install"] == "not run"

    def test_branch_and_worktree_exist(self, repo: Path):
        ok(repo, "create", "login")
        _write_install_marker(target(repo, "login"), "complete")

        report = ok(repo, "status", "login")

        assert (report["state"], report["worktree"], report["install"]) == (
            "resume",
            "present",
            "complete",
        )
        assert ok(repo, "create", "login") == report

    def test_branch_exists_worktree_removed(self, repo: Path):
        ok(repo, "create", "login")
        _commit(target(repo, "login"), "page.txt", "proto: page")
        _git(repo, "worktree", "remove", str(target(repo, "login")))

        report = ok(repo, "status", "login")
        assert (report["state"], report["worktree"]) == ("resume", "missing")
        assert not target(repo, "login").exists()

        created = ok(repo, "create", "login")
        assert created["worktree"] == "present"
        assert (target(repo, "login") / "page.txt").exists()

    def test_worktree_directory_deleted_by_hand(self, repo: Path):
        ok(repo, "create", "login")
        shutil.rmtree(target(repo, "login"))

        assert ok(repo, "status", "login")["worktree"] == "missing"
        ok(repo, "create", "login")
        assert _git(target(repo, "login"), "branch", "--show-current") == "proto/login"

    def test_worktree_exists_install_incomplete(self, repo: Path):
        ok(repo, "create", "login")
        _write_install_marker(target(repo, "login"), "incomplete")

        report = ok(repo, "status", "login")

        assert (report["state"], report["install"]) == ("resume", "incomplete")

    def test_worktree_at_another_path_is_resumed_there(
        self, repo: Path, tmp_path: Path
    ):
        elsewhere = tmp_path / "elsewhere"
        _git(repo, "worktree", "add", "-q", "-b", "proto/login", str(elsewhere))

        report = ok(repo, "status", "login")

        assert (report["state"], report["path"]) == ("resume", str(elsewhere))
        assert ok(repo, "create", "login")["path"] == str(elsewhere)
        assert not target(repo, "login").exists()

    @pytest.mark.parametrize(
        "occupy",
        [
            _occupy_with_a_dir,
            _occupy_with_a_file,
            _occupy_with_an_empty_dir,
            _occupy_with_another_worktree,
            _occupy_with_a_dangling_symlink,
        ],
        ids=lambda f: f.__name__.removeprefix("_occupy_with_"),
    )
    def test_target_directory_holds_something_else(self, repo: Path, occupy):
        path = target(repo, "login")
        occupy(repo, path)
        before = worktree_list(repo)
        contents = _snapshot(path)

        report = ok(repo, "status", "login")
        assert report["state"] == "blocked"
        assert str(path) in report["reason"]

        message = refused(repo, "create", "login")
        assert str(path) in message
        assert "run create with another name" in message
        assert "proto/login" not in branches(repo)
        assert worktree_list(repo) == before
        assert _snapshot(path) == contents

    def test_existing_branch_with_occupied_target_is_blocked(self, repo: Path):
        _git(repo, "branch", "proto/login")
        target(repo, "login").mkdir()

        assert ok(repo, "status", "login")["state"] == "blocked"
        assert "proto/login" in branches(repo)

    def test_branch_checked_out_in_the_main_checkout_is_blocked(self, repo: Path):
        _git(repo, "switch", "-q", "-c", "proto/login")

        report = ok(repo, "status", "login")

        assert report["state"] == "blocked"
        assert str(repo) in report["reason"]
        assert "main checkout" in refused(repo, "create", "login")
        assert not target(repo, "login").exists()
        assert _git(repo, "branch", "--show-current") == "proto/login"

    def test_a_dangling_symlink_over_a_stale_registration_is_blocked(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        shutil.rmtree(path)
        path.symlink_to(path.parent / "nowhere")

        assert ok(repo, "status", "login")["state"] == "blocked"
        assert str(path) in refused(repo, "create", "login")
        assert path.is_symlink()

    def test_a_locked_gone_registration_of_another_branch_names_unlock(
        self, repo: Path
    ):
        path = target(repo, "login")
        _git(repo, "worktree", "add", "-q", "-b", "issue-12", str(path))
        _git(repo, "worktree", "lock", str(path))
        shutil.rmtree(path)

        reason = ok(repo, "status", "login")["reason"]

        assert f"git worktree unlock {path}" in reason

    def test_a_gone_registration_of_another_branch_names_prune(self, repo: Path):
        path = target(repo, "login")
        _git(repo, "worktree", "add", "-q", "-b", "issue-12", str(path))
        shutil.rmtree(path)

        report = ok(repo, "status", "login")

        assert report["state"] == "blocked"
        assert "git worktree prune" in report["reason"]
        assert "issue-12" in report["reason"]


def _nothing(repo: Path) -> None:
    pass


def _present(repo: Path) -> None:
    ok(repo, "create", "login")


def _gone_at_target(repo: Path) -> None:
    ok(repo, "create", "login")
    shutil.rmtree(target(repo, "login"))


def _gone_mid_rebase(repo: Path) -> None:
    ok(repo, "create", "login")
    _start_rebase(target(repo, "login"))
    shutil.rmtree(target(repo, "login"))


def _gone_elsewhere(repo: Path) -> None:
    elsewhere = repo.parent / "elsewhere"
    _git(repo, "worktree", "add", "-q", "-b", "proto/login", str(elsewhere))
    shutil.rmtree(elsewhere)


def _recreated_empty_elsewhere(repo: Path) -> None:
    _gone_elsewhere(repo)
    (repo.parent / "elsewhere").mkdir()


def _replaced_by_a_file_elsewhere(repo: Path) -> None:
    _gone_elsewhere(repo)
    (repo.parent / "elsewhere").write_text("mine\n")


def _locked_and_gone(repo: Path) -> None:
    ok(repo, "create", "login")
    _git(repo, "worktree", "lock", str(target(repo, "login")))
    shutil.rmtree(target(repo, "login"))


def _target_occupied(repo: Path) -> None:
    target(repo, "login").mkdir()


def _other_branch_registered_at_target(repo: Path) -> None:
    _git(repo, "worktree", "add", "-q", "-b", "issue-12", str(target(repo, "login")))
    shutil.rmtree(target(repo, "login"))


def _ref_clash(repo: Path) -> None:
    _git(repo, "branch", "proto/login/x")


def _no_default_branch(repo: Path) -> None:
    _git(repo, "branch", "-q", "-m", "main", "trunk")


def _branch_deleted_under_a_gone_registration(repo: Path) -> None:
    _gone_at_target(repo)
    _git(repo, "update-ref", "-d", "refs/heads/proto/login")


def _held_by_main_checkout(repo: Path) -> None:
    _git(repo, "switch", "-q", "-c", "proto/login")


class TestStatusAndCreateAgree:
    """Whatever status predicts, create does: a blocked status is the same
    refusal from create, and any other status is a create that succeeds."""

    @pytest.mark.parametrize(
        ("setup", "state", "exit_code"),
        [
            (_nothing, "new", 0),
            (_present, "resume", 0),
            (_gone_at_target, "resume", 0),
            (_gone_mid_rebase, "resume", 0),
            (_gone_elsewhere, "resume", 0),
            (_recreated_empty_elsewhere, "blocked", 1),
            (_replaced_by_a_file_elsewhere, "blocked", 1),
            (_locked_and_gone, "blocked", 1),
            (_target_occupied, "blocked", 1),
            (_other_branch_registered_at_target, "blocked", 1),
            (_ref_clash, "blocked", 1),
            (_held_by_main_checkout, "blocked", 1),
            (_no_default_branch, "blocked", 1),
            (_branch_deleted_under_a_gone_registration, "blocked", 1),
        ],
        ids=lambda value: getattr(value, "__name__", str(value)).lstrip("_"),
    )
    def test_create_does_what_status_predicts(
        self, repo: Path, setup, state: str, exit_code: int
    ):
        setup(repo)

        report = ok(repo, "status", "login")
        result = run(repo, "create", "login")

        message = result.stderr.removeprefix("web-prototype worktree: ").strip()
        assert (report["state"], result.returncode) == (state, exit_code)
        assert (message or None) == report.get("reason")

    def test_a_registration_whose_directory_was_recreated_names_prune(self, repo: Path):
        _recreated_empty_elsewhere(repo)
        elsewhere = repo.parent / "elsewhere"

        reason = ok(repo, "status", "login")["reason"]

        assert str(elsewhere) in reason
        assert "run git worktree prune, then create again" in reason
        assert elsewhere.is_dir()
        assert list(elsewhere.iterdir()) == []

        _git(repo, "worktree", "prune")
        created = ok(repo, "create", "login")
        assert (created["path"], created["worktree"]) == (
            str(target(repo, "login")),
            "present",
        )


def _admin_paths(repo: Path, worktree: Path) -> wps.Paths:
    common = (repo / _git(repo, "rev-parse", "--git-common-dir")).resolve()
    return wps.paths_in(common / "worktrees" / worktree.name, common)


class TestCreatesRunOneAtATime:
    def test_create_is_refused_while_another_create_runs(self, repo: Path):
        _gone_at_target(repo)
        before = worktree_list(repo)

        with wps.create_lock(wps.paths(repo)):
            message = refused(repo, "create", "login")

        assert "another create is running in this repository" in message
        assert worktree_list(repo) == before
        assert not target(repo, "login").exists()
        ok(repo, "create", "login")

    def test_a_create_of_a_new_prototype_is_refused_while_another_runs(
        self, repo: Path
    ):
        with wps.create_lock(wps.paths(repo)):
            message = refused(repo, "create", "login")

        assert "another create is running" in message
        assert branches(repo) == ["main"]


class TestGoneWorktreeWithALiveServer:
    def test_a_gone_worktrees_state_is_read_where_the_server_script_writes_it(
        self, repo: Path
    ):
        ok(repo, "create", "login")
        path = target(repo, "login")

        assert _admin_paths(repo, path) == wps.paths(path)

    def test_the_state_of_a_process_that_is_gone_does_not_block(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _write_server_state(path, _a_process_that_is_gone(0))
        shutil.rmtree(path)

        assert ok(repo, "status", "login")["state"] == "resume"
        assert ok(repo, "create", "login")["worktree"] == "present"

    def test_status_and_create_both_refuse_until_the_server_ends(
        self, repo: Path, sleeper
    ):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _write_server_state(
            path,
            {
                "pid": sleeper.pid,
                "port": 1,
                "url": "http://127.0.0.1:1",
                "start_epoch": _start_epoch(sleeper.pid),
            },
        )
        shutil.rmtree(path)
        before = worktree_list(repo)

        report = ok(repo, "status", "login")
        message = refused(repo, "create", "login")

        assert report["state"] == "blocked"
        assert f"kill -- -{sleeper.pid}" in report["reason"]
        assert (
            message.removeprefix("web-prototype worktree: ").strip()
            == (report["reason"])
        )
        assert worktree_list(repo) == before
        os.killpg(sleeper.pid, signal.SIGKILL)
        sleeper.wait(timeout=10)
        assert ok(repo, "create", "login")["worktree"] == "present"

    def test_a_stranger_that_reused_the_pid_does_not_block(self, repo: Path, sleeper):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _write_server_state(path, _a_wrong_start_time(sleeper.pid))
        shutil.rmtree(path)

        assert ok(repo, "status", "login")["state"] == "resume"
        assert ok(repo, "create", "login")["worktree"] == "present"
        assert sleeper.poll() is None

    def test_a_group_whose_leader_has_exited_still_blocks(
        self, repo: Path, orphaned_group
    ):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _write_server_state(path, orphaned_group)
        shutil.rmtree(path)

        reason = ok(repo, "status", "login")["reason"]

        assert f"kill -- -{orphaned_group['pid']}" in reason
        assert "check with ps -A -o pid,pgid,command" in reason
        assert reason in refused(repo, "create", "login")

    @pytest.mark.parametrize(
        "start_epoch", [None, True], ids=["no-start-time", "not-an-int"]
    )
    def test_a_group_with_no_recorded_start_time_does_not_block(
        self, repo: Path, orphaned_group, start_epoch
    ):
        ok(repo, "create", "login")
        path = target(repo, "login")
        state = {k: v for k, v in orphaned_group.items() if k != "start_epoch"}
        if start_epoch is not None:
            state["start_epoch"] = start_epoch
        _write_server_state(path, state)
        shutil.rmtree(path)

        report = ok(repo, "status", "login")

        assert (report["state"], report.get("reason")) == ("resume", None)

    def test_a_malformed_state_of_a_gone_worktree_is_left_as_it_is(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        state = _admin_paths(repo, path).state
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("{not json")
        shutil.rmtree(path)

        assert ok(repo, "status", "login")["state"] == "resume"
        assert state.read_text() == "{not json"


class TestAddFailsAfterTheGoneRegistrationIsRemoved:
    def test_the_refusal_names_the_dropped_operation_and_the_retry(
        self, repo: Path, tmp_path: Path, monkeypatch
    ):
        _gone_mid_rebase(repo)
        _git_wrapper(
            tmp_path,
            monkeypatch,
            '*" worktree add "*',
            'echo "fatal: no" >&2; exit 128',
        )

        message = refused(repo, "create", "login")

        assert "the rebase in progress there was dropped" in message
        assert f"git worktree add {target(repo, 'login')} proto/login" in message
        assert str(target(repo, "login")) not in worktree_list(repo)
        assert "proto/login" in branches(repo)

    def test_a_refused_removal_of_the_gone_registration_is_relayed(
        self, repo: Path, tmp_path: Path, monkeypatch
    ):
        _gone_at_target(repo)
        before = worktree_list(repo)
        _git_wrapper(
            tmp_path,
            monkeypatch,
            '*" worktree remove "*',
            'echo "fatal: refused" >&2; exit 128',
        )

        message = refused(repo, "create", "login")

        assert message.startswith("web-prototype worktree: git worktree failed: ")
        assert "fatal: refused" in message
        assert worktree_list(repo) == before


class TestLockedStepsCheckAgain:
    """The steps that run under the worktree lock check the state again, so
    a change made before the lock was taken is not acted on."""

    def test_create_does_not_remove_a_worktree_made_since_it_looked(self, repo: Path):
        _gone_at_target(repo)
        seen = wpw.load_repo(repo).holding("proto/login")
        _git(repo, "worktree", "prune")
        ok(repo, "create", "login")
        (target(repo, "login") / "draft.txt").write_text("new work\n")

        with pytest.raises(wpw.Refused, match="changed while create ran"):
            wpw.replace_gone_registration(repo, seen, target(repo, "login"))

        assert (target(repo, "login") / "draft.txt").read_text() == "new work\n"

    def test_remove_refuses_an_operation_started_since_it_looked(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        seen = wpw.load_repo(repo).holding("proto/login")
        _start_rebase(path)

        with pytest.raises(wpw.Refused, match="rebase is in progress"):
            wpw.remove_locked(repo, seen, "login", wps.paths(path))

        assert path.is_dir()

    def test_remove_refuses_a_worktree_moved_since_it_looked(
        self, repo: Path, tmp_path: Path
    ):
        ok(repo, "create", "login")
        path = target(repo, "login")
        seen = wpw.load_repo(repo).holding("proto/login")
        moved = tmp_path / "moved"
        _git(repo, "worktree", "move", str(path), str(moved))

        with pytest.raises(wpw.Refused, match="moved while remove ran"):
            wpw.remove_locked(repo, seen, "login", wps.paths(moved))

        assert moved.is_dir()


@pytest.fixture
def hanging_git(tmp_path: Path, monkeypatch) -> None:
    """A `git` first on PATH that never answers."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "git"
    fake.write_text("#!/bin/sh\nexec sleep 30\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


class TestGitThatNeverAnswers:
    def test_a_git_call_times_out_as_a_refusal(self, repo: Path, hanging_git):
        started = time.monotonic()

        with pytest.raises(wpw.Refused, match=r"git status timed out after 0\.5 s"):
            wpw.git(repo, "status", timeout_s=0.5)

        assert time.monotonic() - started < 10

    def test_the_server_scripts_git_call_times_out_too(self, repo: Path, hanging_git):
        with pytest.raises(wps.ScriptError, match=r"timed out after 0\.5 s"):
            wps.paths(repo, timeout_s=0.5)


# --- where ---------------------------------------------------------------------


class TestWhereAmI:
    def test_main_checkout_on_a_feature_branch(self, repo: Path):
        _git(repo, "switch", "-q", "-c", "feature/x")
        report = ok(repo, "where")
        assert (report["kind"], report["branch"]) == ("main", "feature/x")

    def test_main_checkout_from_a_subdirectory(self, repo: Path):
        (repo / "src").mkdir()
        report = ok(repo / "src", "where")
        assert (report["kind"], report["path"]) == ("main", str(repo))

    def test_detached_main_checkout_is_main(self, repo: Path):
        _git(repo, "switch", "-q", "--detach")
        report = ok(repo, "where")
        assert (report["kind"], report["branch"]) == ("main", None)

    def test_main_checkout_on_a_proto_branch(self, repo: Path):
        _git(repo, "switch", "-q", "-c", "proto/login")
        assert ok(repo, "where")["kind"] == "main"

    def test_prototype_worktree(self, repo: Path):
        ok(repo, "create", "login")
        (target(repo, "login") / "src").mkdir()
        report = ok(target(repo, "login") / "src", "where")
        assert (report["kind"], report["name"], report["path"]) == (
            "prototype",
            "login",
            str(target(repo, "login")),
        )

    def test_other_worktree(self, repo: Path, tmp_path: Path):
        other = tmp_path / "issue"
        _git(repo, "worktree", "add", "-q", "-b", "issue-12", str(other))
        assert ok(other, "where")["kind"] == "other"

    def test_detached_linked_worktree_is_other(self, repo: Path, tmp_path: Path):
        other = tmp_path / "detached"
        _git(repo, "worktree", "add", "-q", "--detach", str(other))
        report = ok(other, "where")
        assert (report["kind"], report["branch"]) == ("other", None)

    def test_outside_a_repository(self, tmp_path: Path):
        empty = tmp_path / "empty"
        empty.mkdir()
        assert "not a git repository" in refused(empty, "where")


# --- list ----------------------------------------------------------------------


class TestListPrototypes:
    def test_lists_each_prototype_worktree(self, repo: Path, tmp_path: Path):
        ok(repo, "create", "login")
        ok(repo, "create", "cart")
        _git(repo, "worktree", "add", "-q", "-b", "issue-12", str(tmp_path / "issue"))
        _git(repo, "branch", "proto/orphan")

        report = ok(repo, "list")

        assert report["main"] == str(repo)
        assert sorted(report["prototypes"], key=lambda p: p["name"]) == [
            {"name": "cart", "path": str(target(repo, "cart")), "branch": "proto/cart"},
            {
                "name": "login",
                "path": str(target(repo, "login")),
                "branch": "proto/login",
            },
        ]

    def test_skips_the_main_checkout_and_a_deleted_worktree(self, repo: Path):
        ok(repo, "create", "login")
        shutil.rmtree(target(repo, "login"))
        _git(repo, "switch", "-q", "-c", "proto/main-copy")

        assert ok(repo, "list")["prototypes"] == []

    def test_a_repository_without_prototypes_lists_none(self, repo: Path):
        assert ok(repo, "list") == {"main": str(repo), "prototypes": []}

    def test_from_inside_a_prototype_worktree(self, repo: Path):
        ok(repo, "create", "login")
        report = ok(target(repo, "login"), "list")
        assert report["main"] == str(repo)
        assert [p["name"] for p in report["prototypes"]] == ["login"]

    @pytest.mark.skipif(
        not _git_at_least(2, 36), reason="git before 2.36 has no worktree list -z"
    )
    def test_a_path_with_a_newline_and_spaces(self, repo: Path, tmp_path: Path):
        odd = tmp_path / "odd\nname with space"
        _git(repo, "worktree", "add", "-q", "-b", "proto/odd", str(odd))
        assert ok(repo, "list")["prototypes"] == [
            {"name": "odd", "path": str(odd), "branch": "proto/odd"}
        ]


class TestParseWorktreeList:
    def test_newline_form(self):
        text = (
            "worktree /a\nHEAD 1\nbranch refs/heads/main\n\n"
            "worktree /b\nHEAD 2\ndetached\n\n"
            "worktree /c\nHEAD 3\nbranch refs/heads/proto/x\nprunable gitdir file points to non-existent location\n\n"
        )
        assert wpw.parse_worktree_list(text, "\n") == [
            wpw.Worktree(Path("/a"), "main"),
            wpw.Worktree(Path("/b"), None),
            wpw.Worktree(Path("/c"), "proto/x", prunable=True),
        ]


# --- remove --------------------------------------------------------------------


def _write_server_state(worktree: Path, state: dict) -> None:
    where = wps.paths(worktree)
    where.state_dir.mkdir(parents=True, exist_ok=True)
    where.state.write_text(json.dumps(state), encoding="utf-8")


def _wait_until(condition, what: str, *, tries: int = 100) -> None:
    for _ in range(tries):
        if condition():
            return
        time.sleep(0.1)
    raise AssertionError(f"gave up waiting for {what}")


def _reaped_pid() -> int:
    """The pid of a child that has exited and been reaped: no process this
    user can see has it, short of the pid being reused at once."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=10)
    return child.pid


def _no_start_time(live_pid: int) -> dict:
    return {"pid": live_pid, "port": 1, "url": "http://127.0.0.1:1"}


def _a_wrong_start_time(live_pid: int) -> dict:
    """A live group leader whose start time is an hour off the record: the
    pid was reused."""
    return {**_no_start_time(live_pid), "start_epoch": _start_epoch(live_pid) - 3600}


def _a_process_that_is_gone(live_pid: int) -> dict:
    return {**_no_start_time(_reaped_pid()), "start_epoch": 1}


def _start_epoch(pid: int) -> int:
    for _ in range(50):
        epoch = wps.process_start_epoch(pid)
        if epoch is not None:
            return epoch
        time.sleep(0.1)
    raise AssertionError(f"ps gave no start time for {pid}")


class TestSafeRemoval:
    def test_removes_the_worktree_keeps_the_branch_and_restores(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _commit(path, "page.txt", "proto: page")

        report = ok(path, "remove", "login")

        assert not path.exists()
        assert "proto/login" in branches(repo)
        assert report["restore"] == f"git worktree add {path} proto/login"
        assert report["main"] == str(repo)
        assert ok(repo, "list")["prototypes"] == []
        restore = subprocess.run(report["restore"], shell=True, cwd=repo, check=False)
        assert restore.returncode == 0
        assert (path / "page.txt").exists()

    def test_a_wholly_ignored_dependency_directory_does_not_block(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / ".gitignore").write_text("node_modules/\n")
        _git(path, "add", ".gitignore")
        _git(path, "commit", "-q", "-m", "chore: ignore")
        (path / "node_modules").mkdir()
        (path / "node_modules" / "dep.js").write_text("x\n")

        ok(repo, "remove", "login")

        assert not path.exists()

    def test_a_pid_no_process_can_have_is_discarded_not_a_traceback(self, repo: Path):
        ok(repo, "create", "login")
        _write_server_state(
            target(repo, "login"),
            {"pid": 2**63, "port": 1, "url": "http://127.0.0.1:1", "start_epoch": 1},
        )

        ok(repo, "remove", "login")

        assert not target(repo, "login").exists()

    @pytest.mark.parametrize(
        "recorded",
        [_no_start_time, _a_wrong_start_time, _a_process_that_is_gone],
        ids=lambda f: f.__name__.lstrip("_").replace("_", "-"),
    )
    def test_state_of_a_process_that_is_not_the_server_does_not_block(
        self, repo: Path, sleeper, recorded
    ):
        ok(repo, "create", "login")
        _write_server_state(target(repo, "login"), recorded(sleeper.pid))

        ok(repo, "remove", "login")

        assert not target(repo, "login").exists()
        assert sleeper.poll() is None  # never signalled

    def test_restore_command_quotes_the_path(self, tmp_path: Path):
        root = tmp_path / "my app"
        root.mkdir()
        _init(root)
        _commit(root, "seed.txt", "chore: seed")
        ok(root, "create", "login")

        report = ok(root, "remove", "login")

        assert report["restore"] == (
            f"git worktree add '{target(root, 'login')}' proto/login"
        )
        subprocess.run(report["restore"], shell=True, cwd=root, check=True)
        assert _git(target(root, "login"), "branch", "--show-current") == "proto/login"

    def test_no_such_prototype(self, repo: Path):
        assert "no worktree holds proto/login" in refused(repo, "remove", "login")

    def test_never_removes_the_main_checkout(self, repo: Path):
        _git(repo, "switch", "-q", "-c", "proto/login")
        assert "no worktree holds" in refused(repo, "remove", "login")
        assert (repo / ".git").is_dir()
        assert _git(repo, "branch", "--show-current") == "proto/login"

    def test_refused_while_an_unresponsive_server_lives(self, repo: Path, sleeper):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _write_server_state(
            path,
            {
                "pid": sleeper.pid,
                "port": 1,
                "url": "http://127.0.0.1:1",
                "start_epoch": _start_epoch(sleeper.pid),
            },
        )

        message = refused(repo, "remove", "login")

        assert "(unresponsive); stop it first" in message
        assert path.exists()

    def test_refused_while_a_running_server_answers(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        port = wps.pick_free_port()
        server = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
            cwd=path,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        url = f"http://127.0.0.1:{port}"
        try:
            _wait_until(lambda: wps.http_answers(url), f"{url} to answer")
            _write_server_state(
                path,
                {
                    "pid": server.pid,
                    "port": port,
                    "url": url,
                    "start_epoch": _start_epoch(server.pid),
                },
            )

            message = refused(repo, "remove", "login")

            assert "(running); stop it first" in message
            assert path.exists()
        finally:
            os.killpg(server.pid, signal.SIGKILL)
            server.wait(timeout=10)

    def test_refused_while_the_group_of_an_exited_server_lives(
        self, repo: Path, orphaned_group
    ):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _write_server_state(path, orphaned_group)

        message = refused(repo, "remove", "login")

        assert f"kill -- -{orphaned_group['pid']}" in message
        assert "then remove again" in message
        assert path.exists()

    def test_remove_is_refused_while_the_server_lock_is_held(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")

        with wps.worktree_lock(wps.paths(path)):
            message = refused(repo, "remove", "login")

        assert "another start, stop, find, install, or remove is running" in message
        assert path.exists()
        ok(repo, "remove", "login")


class TestALockTakenAfterRemove:
    def test_does_not_bring_the_removed_worktrees_admin_dir_back(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        late = wps.paths(path)  # read before the removal, used after it
        ok(repo, "remove", "login")

        with (
            pytest.raises(wps.ScriptError, match="was the worktree removed"),
            wps.worktree_lock(late),
        ):
            pass

        assert not late.state_dir.parent.exists()
        assert not path.exists()


#: How many files a refused remove names before it gives a count.
LISTED_FILES = 20


class TestDirtyRemovalIsRefused:
    def test_lists_modified_and_untracked_files(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / "seed.txt").write_text("changed\n")
        (path / "new dir").mkdir()
        (path / "new dir" / "b.txt").write_text("new\n")
        (path / "a.txt").write_text("new\n")

        message = refused(repo, "remove", "login")

        assert message_lines(message) == ["a.txt", "new dir/b.txt", "seed.txt"]
        assert path.exists()
        assert (path / "seed.txt").read_text() == "changed\n"

    def test_a_deleted_file_counts(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / "seed.txt").unlink()

        assert message_lines(refused(repo, "remove", "login")) == ["seed.txt"]
        assert path.exists()

    def test_a_staged_new_file_counts(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / "new.txt").write_text("new\n")
        _git(path, "add", "new.txt")

        assert message_lines(refused(repo, "remove", "login")) == ["new.txt"]
        assert path.exists()

    def test_staged_and_renamed_files_count(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _git(path, "mv", "seed.txt", "moved.txt")

        (path / "z.txt").write_text("new\n")

        message = refused(repo, "remove", "login")

        assert message_lines(message) == ["moved.txt", "z.txt"]
        assert path.exists()

    def test_a_long_list_shows_the_first_files_and_a_count(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        for n in range(50):
            (path / f"f{n:02}.txt").write_text("new\n")

        lines = message_lines(refused(repo, "remove", "login"))

        assert lines == [
            *(f"f{n:02}.txt" for n in range(LISTED_FILES)),
            f"and {50 - LISTED_FILES} more",
        ]

    def test_a_list_at_the_cap_has_no_count(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        for n in range(LISTED_FILES):
            (path / f"f{n:02}.txt").write_text("new\n")

        lines = message_lines(refused(repo, "remove", "login"))

        assert lines == [f"f{n:02}.txt" for n in range(LISTED_FILES)]

    def test_a_wholly_ignored_directory_is_listed_once(self, repo: Path):
        (repo / ".gitignore").write_text("secrets\n")
        _git(repo, "add", ".gitignore")
        _git(repo, "commit", "-q", "-m", "chore: ignore")
        ok(repo, "create", "login")
        deep = target(repo, "login") / "secrets" / "deep"
        deep.mkdir(parents=True)
        for index in range(3):
            (deep / f"k{index}").write_text("s\n")

        assert message_lines(refused(repo, "remove", "login")) == ["secrets/"]

    def test_a_rename_in_the_working_tree_lists_its_new_path(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / "seed.txt").rename(path / "moved.txt")
        _git(path, "add", "-N", "moved.txt")

        assert message_lines(refused(repo, "remove", "login")) == ["moved.txt"]


class TestCreateLeavesOtherWorktreesAlone:
    def test_resuming_clears_only_its_own_stale_registration(
        self, repo: Path, tmp_path: Path
    ):
        moved_from, moved_to = tmp_path / "ext", tmp_path / "ext-moved"
        _git(repo, "worktree", "add", "-q", "-b", "feature", str(moved_from))
        _git(
            repo, "worktree", "add", "-q", "-b", "proto/x", str(tmp_path / "elsewhere")
        )
        moved_from.rename(moved_to)
        shutil.rmtree(tmp_path / "elsewhere")

        ok(repo, "create", "x")

        assert _git(moved_to, "branch", "--show-current") == "feature"
        assert _git(target(repo, "x"), "branch", "--show-current") == "proto/x"


class TestIgnoredFilesBlockRemoval:
    def test_an_ignored_env_file_is_listed_and_kept(self, repo: Path):
        (repo / ".gitignore").write_text(".env.local\nnode_modules/\n")
        _git(repo, "add", ".gitignore")
        _git(repo, "commit", "-q", "-m", "chore: ignore")
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / ".env.local").write_text("SECRET=1\n")
        (path / "node_modules").mkdir()
        (path / "node_modules" / "dep.js").write_text("x\n")

        message = refused(repo, "remove", "login")

        assert message_lines(message) == [".env.local"]
        assert (path / ".env.local").read_text() == "SECRET=1\n"


class TestFailuresNeverTraceback:
    def test_an_unreadable_server_state_is_a_message(self, repo: Path):
        ok(repo, "create", "login")
        state = wps.paths(target(repo, "login")).state
        state.mkdir(parents=True)
        (state / "child").write_text("x\n")

        message = refused(repo, "remove", "login")

        assert message.startswith("web-prototype worktree: ")
        assert "state.json" in message
        assert target(repo, "login").exists()

    @pytest.mark.parametrize(
        "args", [("bogus",), ("status",), ("status", "-x"), ("list", "--nope")]
    )
    def test_usage_errors_exit_1_with_nothing_on_stdout(self, repo: Path, args):
        assert "usage" in refused(repo, *args)


class TestLockedWorktreeWhoseDirectoryIsGone:
    def test_is_blocked_with_the_unlock_command(self, repo: Path):
        ok(repo, "create", "b")
        path = target(repo, "b")
        _git(repo, "worktree", "lock", str(path))
        shutil.rmtree(path)

        report = ok(repo, "status", "b")

        assert report["state"] == "blocked"
        assert f"git worktree unlock {path}" in report["reason"]
        assert f"git worktree unlock {path}" in refused(repo, "create", "b")
        assert "then create again" in report["reason"]
        assert not path.exists()
        assert ok(repo, "list")["prototypes"] == []
        assert "no worktree holds proto/b" in refused(repo, "remove", "b")


class TestBaseIsTheBranchNotATag:
    def test_a_tag_named_like_the_default_branch_is_ignored(self, repo: Path):
        _git(repo, "tag", "main")
        _commit(repo, "later.txt", "chore: later")

        ok(repo, "create", "x")

        assert _git(target(repo, "x"), "rev-parse", "HEAD") == _git(
            repo, "rev-parse", "refs/heads/main"
        )


class TestBranchNameClashes:
    @pytest.mark.parametrize("existing", ["proto/login/x", "proto"])
    def test_status_says_blocked_when_git_cannot_create_the_branch(
        self, repo: Path, existing: str
    ):
        _git(repo, "branch", existing)

        report = ok(repo, "status", "login")

        assert report["state"] == "blocked"
        assert existing in report["reason"]
        assert existing in refused(repo, "create", "login")
        assert not target(repo, "login").exists()


class TestFileNamesWithControlCharacters:
    def test_are_listed_quoted_on_one_line(self, repo: Path):
        ok(repo, "create", "login")
        (target(repo, "login") / "a\nb.txt").write_text("x\n")

        message = refused(repo, "remove", "login")

        assert message.splitlines()[1].strip() == '"a\\nb.txt"'


class TestIgnoredFilesInsideATrackedBuildDirectory:
    def test_count_while_a_wholly_ignored_nested_dependency_dir_does_not(
        self, repo: Path
    ):
        (repo / "build").mkdir()
        (repo / "build" / "keep.txt").write_text("tracked\n")
        (repo / ".gitignore").write_text("build/*.keystore\nnode_modules/\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "chore: build dir")
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / "build" / "release.keystore").write_text("key\n")
        for deps in (path / "node_modules" / "x", path / "pkg" / "node_modules"):
            deps.mkdir(parents=True)
            (deps / "a.js").write_text("x\n")

        message = refused(repo, "remove", "login")

        assert message_lines(message) == ["build/release.keystore"]
        assert (path / "build" / "release.keystore").exists()


class TestOperationsInProgress:
    """A rebase or bisect detaches HEAD; the worktree still counts as on the
    branch it left."""

    def test_a_rebase_in_a_prototype_worktree_keeps_it_the_prototype(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _start_rebase(path)

        status = ok(repo, "status", "login")
        assert (status["state"], status["path"], status["in_progress"]) == (
            "resume",
            str(path),
            "rebase",
        )
        assert [p["name"] for p in ok(repo, "list")["prototypes"]] == ["login"]
        here = ok(path, "where")
        assert (here["kind"], here["name"], here["in_progress"]) == (
            "prototype",
            "login",
            "rebase",
        )
        assert ok(repo, "create", "login") == status
        assert "a rebase is in progress" in refused(repo, "remove", "login")
        assert path.exists()

    def test_a_bisect_in_a_prototype_worktree_keeps_it_the_prototype(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _start_bisect(path)

        here = ok(path, "where")
        status = ok(repo, "status", "login")

        assert (here["kind"], here["in_progress"]) == ("prototype", "bisect")
        assert status["in_progress"] == "bisect"
        assert ok(repo, "create", "login") == status
        assert "a bisect is in progress" in refused(repo, "remove", "login")

    def test_a_bisect_that_keeps_head_on_the_branch_still_blocks_remove(
        self, repo: Path
    ):
        ok(repo, "create", "login")
        path = target(repo, "login")
        for index in range(3):
            _commit(path, f"p{index}.txt", f"proto: {index}")
        _git(path, "bisect", "start", "--no-checkout", "HEAD", "HEAD~3")
        assert _git(path, "branch", "--show-current") == "proto/login"

        assert ok(repo, "status", "login")["in_progress"] == "bisect"
        assert ok(path, "where")["in_progress"] == "bisect"
        assert "a bisect is in progress" in refused(repo, "remove", "login")
        assert path.exists()

    def test_an_am_in_progress_is_named_as_an_am(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        (path / "page.txt").write_text("first\n")
        _git(path, "add", "page.txt")
        _git(path, "commit", "-q", "-m", "proto: page")
        (path / "page.txt").write_text("second\n")
        _git(path, "commit", "-q", "-am", "proto: change")
        patch = _git(path, "format-patch", "-1", "-o", str(path.parent / "patches"))
        _git(path, "reset", "-q", "--hard", "HEAD~1")
        (path / "page.txt").write_text("other\n")
        _git(path, "commit", "-q", "-am", "proto: other")
        applied = subprocess.run(
            ["git", "am", patch.strip()],
            cwd=path,
            capture_output=True,
            env=hermetic_git_env(),
            check=False,
        )
        assert applied.returncode != 0, "the patch should not apply"

        assert ok(repo, "status", "login")["in_progress"] == "am"
        assert "an am is in progress" in refused(repo, "remove", "login")

    def test_a_rebase_of_the_branch_in_the_main_checkout_is_blocked(self, repo: Path):
        _git(repo, "switch", "-q", "-c", "proto/login")
        _start_rebase(repo)

        report = ok(repo, "status", "login")

        assert report["state"] == "blocked"
        assert "main checkout" in report["reason"]

    @pytest.mark.parametrize(
        "relative",
        [
            False,
            pytest.param(
                True,
                marks=pytest.mark.skipif(
                    not _git_at_least(2, 48),
                    reason="git before 2.48 has no worktree.useRelativePaths",
                ),
            ),
        ],
        ids=["absolute", "relative"],
    )
    @pytest.mark.parametrize(
        ("operation", "start"),
        [("rebase", _start_rebase), ("bisect", _start_bisect)],
        ids=["rebase", "bisect"],
    )
    def test_a_gone_worktree_mid_operation_is_resumed_at_the_target(
        self, repo: Path, tmp_path: Path, operation: str, start, relative: bool
    ):
        elsewhere = tmp_path / "elsewhere"
        config = ["-c", f"worktree.useRelativePaths={str(relative).lower()}"]
        _git(repo, *config, "worktree", "add", "-q", "-b", "proto/x", str(elsewhere))
        start(elsewhere)
        shutil.rmtree(elsewhere)

        status = ok(repo, "status", "x")
        assert (status["state"], status["worktree"], status["in_progress"]) == (
            "resume",
            "missing",
            operation,
        )

        created = ok(repo, "create", "x")

        assert "in_progress" not in created
        assert created["discarded"] == operation
        assert "in_progress" not in ok(repo, "status", "x")
        assert created["path"] == str(target(repo, "x"))
        assert _git(target(repo, "x"), "branch", "--show-current") == "proto/x"


def _git_wrapper(tmp_path: Path, monkeypatch, pattern: str, action: str) -> Path:
    """Put a `git` first on PATH that runs the real one, except that a call
    whose arguments match the shell case `pattern` appends them to the
    returned marker file and runs `action` instead."""
    real = shutil.which("git")
    assert real
    bin_dir = tmp_path / "wrapper-bin"
    bin_dir.mkdir()
    marker = tmp_path / "intercepted"
    wrapper = bin_dir / "git"
    script = (
        "#!/bin/sh\n"
        'case " $* " in\n'
        f'  {pattern}) echo "$*" >> "{marker}"; {action};;\n'
        "esac\n"
        f'exec "{real}" "$@"\n'
    )
    wrapper.write_text(script)
    wrapper.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return marker


class TestGitWithoutNulSeparatedWorktreeList:
    """git before 2.36 has no `worktree list -z`; the newline form is read."""

    @pytest.fixture
    def spaced(self, repo: Path, tmp_path: Path, monkeypatch) -> Path:
        spaced = tmp_path / "my proto"
        _git(repo, "worktree", "add", "-q", "-b", "proto/login", str(spaced))
        self.marker = _git_wrapper(
            tmp_path,
            monkeypatch,
            '*" worktree list --porcelain -z "*',
            'echo "unknown switch" >&2; exit 129',
        )
        return spaced

    def test_list_reads_the_newline_form(self, repo: Path, spaced: Path):
        listed = ok(repo, "list")["prototypes"]

        assert listed == [
            {"name": "login", "path": str(spaced), "branch": "proto/login"}
        ]
        assert "worktree list --porcelain -z" in self.marker.read_text()

    def test_status_reads_the_newline_form(self, repo: Path, spaced: Path):
        assert ok(repo, "status", "login")["path"] == str(spaced)
        assert "worktree list --porcelain -z" in self.marker.read_text()


class TestGitRefusesTheRemoval:
    def test_gits_message_is_relayed_and_the_worktree_stays(self, repo: Path):
        ok(repo, "create", "login")
        path = target(repo, "login")
        _git(repo, "worktree", "lock", "--reason", "kept", str(path))

        message = refused(repo, "remove", "login")

        assert message.startswith("web-prototype worktree: git worktree failed: ")
        assert "locked" in message
        assert path.is_dir()
        assert "proto/login" in branches(repo)


class TestOddPathsNeverTraceback:
    def test_a_symlink_loop_as_the_repository_is_a_refusal(self, tmp_path: Path):
        loop = tmp_path / "loop"
        loop.symlink_to("loop")

        message = refused(tmp_path, "status", "a", "--repo", str(loop))

        assert message.startswith("web-prototype worktree: not a git repository")

    def test_server_paths_read_git_output_that_is_not_utf8(
        self, repo: Path, tmp_path: Path, monkeypatch
    ):
        _git_wrapper(
            tmp_path,
            monkeypatch,
            '*" rev-parse --git-dir --git-common-dir "*',
            r"printf '/tmp/x\377\n/tmp/x\377\n'; exit 0",
        )

        where = wps.paths(repo)

        assert where.state_dir.parent.name == "x\udcff"
