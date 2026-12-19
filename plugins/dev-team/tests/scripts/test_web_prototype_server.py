"""Tests for scripts/web_prototype_server.py (the /web-prototype dev-server script).

Detection runs over an in-memory file set. Anything that starts a process uses a
stdlib `http.server` fixture command, runs the script as a real subprocess so no
child is left as a zombie of the test run, and stops what it started.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
# importlib import mode does not put this directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import web_prototype_server as wps
from git_fixtures import commit as _commit
from git_fixtures import git as _git
from git_fixtures import isolate_git

posix_only = pytest.mark.skipif(
    sys.platform.startswith("win"), reason="the server script is POSIX only"
)

#: The start time fakes report for every pid, and `_write_state` records.
START_EPOCH = 1_700_000_000

FIXTURES = Path(__file__).parent / "fixtures" / "web_prototype"
SCRIPT = SCRIPTS_DIR / "web_prototype_server.py"
SERVE = FIXTURES / "serve.py"


@pytest.fixture(autouse=True)
def _hermetic_git(monkeypatch, tmp_path):
    """Keep git away from the host config, an inherited GIT_DIR, and any
    repository above the temporary directory."""
    isolate_git(monkeypatch, [tmp_path.parent])


@pytest.fixture
def main_repo(tmp_path: Path) -> Path:
    root = tmp_path / "main"
    root.mkdir()
    _git(root, "init", "-q", "--initial-branch=main")
    return root


def _worktree(main: Path, name: str) -> Path:
    path = main.parent / name
    _git(main, "worktree", "add", "-q", "-b", f"proto/{name}", str(path))
    return path


@pytest.fixture
def worktrees(main_repo: Path) -> tuple[Path, Path]:
    _git(main_repo, "config", "user.email", "test@test.com")
    _git(main_repo, "config", "user.name", "Test")
    _commit(main_repo, "seed.txt", "chore: seed")
    return _worktree(main_repo, "one"), _worktree(main_repo, "two")


class FakeFiles:
    """An in-memory project: name -> text. Satisfies the `Files` protocol."""

    def __init__(self, files: dict[str, str]):
        self.files = files

    def read_text(self, name: str) -> str | None:
        return self.files.get(name)

    def exists(self, name: str) -> bool:
        return name in self.files


def _pkg(**scripts: str) -> str:
    return json.dumps({"scripts": scripts})


class TestDevCommandByScript:
    @pytest.mark.parametrize(
        ("script", "body", "expected"),
        [
            (
                "dev:prototype",
                "vite",
                "npm run dev:prototype -- --port {port} --strictPort --host 127.0.0.1",
            ),
            ("dev", "next dev", "npm run dev -- -p {port} -H 127.0.0.1"),
            ("start", "ng serve", "npm run start -- --port {port} --host 127.0.0.1"),
            (
                "start",
                "react-scripts start",
                "HOST=127.0.0.1 PORT={port} npm run start",
            ),
        ],
    )
    def test_the_command_passes_the_port_in_the_frameworks_form(
        self, script, body, expected
    ):
        found = wps.detect(FakeFiles({"package.json": _pkg(**{script: body})}))

        assert found.dev_command == expected
        assert found.script == script
        assert not found.needs_command

    def test_react_scripts_is_not_detected_from_a_build_script(self):
        found = wps.detect(
            FakeFiles({"package.json": _pkg(start="react-scripts build")})
        )

        assert found.needs_command

    def test_vite_is_not_detected_from_a_build_script(self):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev="vite build")}))

        assert found.needs_command

    @pytest.mark.parametrize(
        "body", ["vite-node server.js", "node vite-server.js", "vitest"]
    )
    def test_a_tool_that_only_resembles_vite_is_not_vite(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.needs_command

    @pytest.mark.parametrize(
        "body", ["vite --open", "npx vite", "./node_modules/.bin/vite"]
    )
    def test_vite_is_found_however_it_is_invoked(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert (
            found.dev_command
            == "npm run dev -- --port {port} --strictPort --host 127.0.0.1"
        )

    def test_precedence_is_dev_prototype_then_dev_then_start(self):
        scripts = {"dev:prototype": "vite", "dev": "vite", "start": "vite"}

        chosen = []
        for removed in ("", "dev:prototype", "dev"):
            scripts.pop(removed, None)
            chosen.append(
                wps.detect(FakeFiles({"package.json": _pkg(**scripts)})).script
            )

        assert chosen == ["dev:prototype", "dev", "start"]

    def test_an_empty_script_is_skipped(self):
        files = FakeFiles(
            {"package.json": _pkg(**{"dev:prototype": "  ", "dev": "vite"})}
        )

        assert wps.detect(files).script == "dev"

    def test_a_script_with_no_known_port_form_needs_a_configured_command(self):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev="node server.js")}))

        assert found.dev_command is None
        assert found.needs_command
        assert "node server.js" in found.reason

    @pytest.mark.parametrize(
        "body",
        [
            "PORT=3000 react-scripts start",
            "cross-env PORT=3000 react-scripts start",
            "vite --port 3000",
            "vite --port=3000",
            "next dev -p 3000",
            "next dev -p3000",
            "ng serve --port 4300",
        ],
    )
    def test_a_script_that_already_sets_a_port_needs_a_configured_command(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.dev_command is None
        assert found.needs_command
        assert "already sets a port" in found.reason
        assert body in found.reason

    def test_a_script_that_sets_a_port_is_not_replaced_by_a_marker_guess(self):
        files = FakeFiles(
            {"package.json": _pkg(dev="vite --port 3000"), "vite.config.ts": ""}
        )

        assert wps.detect(files).needs_command

    def test_an_unknown_script_is_not_replaced_by_a_marker_guess(self):
        files = FakeFiles(
            {"package.json": _pkg(dev="node server.js"), "vite.config.ts": ""}
        )

        assert wps.detect(files).needs_command

    def test_malformed_package_json_falls_back_to_markers(self):
        files = FakeFiles({"package.json": "{not json", "vite.config.ts": ""})

        assert (
            wps.detect(files).dev_command
            == "npx --no -- vite --port {port} --strictPort --host 127.0.0.1"
        )


class TestDevCommandByMarker:
    @pytest.mark.parametrize(
        ("marker", "expected"),
        [
            (
                "vite.config.ts",
                "npx --no -- vite --port {port} --strictPort --host 127.0.0.1",
            ),
            (
                "svelte.config.js",
                "npx --no -- vite dev --port {port} --strictPort --host 127.0.0.1",
            ),
            ("next.config.mjs", "npx --no -- next dev -p {port} -H 127.0.0.1"),
            (
                "angular.json",
                "npx --no -p @angular/cli -- ng serve --port {port} --host 127.0.0.1",
            ),
        ],
    )
    def test_a_framework_marker_picks_its_command(self, marker, expected):
        found = wps.detect(FakeFiles({marker: ""}))

        assert found.dev_command == expected
        assert found.script is None

    def test_markers_inside_node_modules_are_not_considered(self, tmp_path):
        nested = tmp_path / "node_modules" / "vite" / "vite.config.ts"
        nested.parent.mkdir(parents=True)
        nested.write_text("")

        found = wps.detect(wps.DiskFiles(tmp_path))

        assert found.needs_command

    def test_a_sveltekit_project_runs_vite_dev_not_plain_vite(self):
        found = wps.detect(FakeFiles({"svelte.config.js": "", "vite.config.ts": ""}))

        assert (
            found.dev_command
            == "npx --no -- vite dev --port {port} --strictPort --host 127.0.0.1"
        )

    def test_a_package_json_with_only_build_and_test_scripts_falls_to_the_markers(
        self,
    ):
        files = FakeFiles(
            {
                "package.json": _pkg(build="vite build", test="vitest"),
                "vite.config.ts": "",
            }
        )

        found = wps.detect(files)

        assert (
            found.dev_command
            == "npx --no -- vite --port {port} --strictPort --host 127.0.0.1"
        )
        assert found.script is None

    def test_a_project_with_no_signal_needs_a_configured_command(self):
        assert wps.detect(FakeFiles({})).needs_command


class TestInstallCommand:
    @pytest.mark.parametrize(
        ("lockfile", "expected"),
        [
            ("package-lock.json", "npm ci"),
            ("pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
            ("yarn.lock", "yarn install --frozen-lockfile"),
            (None, None),
        ],
    )
    def test_the_install_command_follows_the_lockfile(self, lockfile, expected):
        files = {lockfile: ""} if lockfile else {}

        assert wps.detect(FakeFiles(files)).install_command == expected

    def test_a_bun_lockfile_gives_no_install_command(self):
        assert wps.detect(FakeFiles({"bun.lockb": ""})).install_command is None

    @pytest.mark.parametrize(
        ("lockfiles", "expected"),
        [
            (["yarn.lock", "package-lock.json"], "npm ci"),
            (["yarn.lock", "pnpm-lock.yaml"], "pnpm install --frozen-lockfile"),
        ],
    )
    def test_with_two_lockfiles_npm_wins_over_pnpm_wins_over_yarn(
        self, lockfiles, expected
    ):
        files = FakeFiles(dict.fromkeys(lockfiles, ""))

        assert wps.detect(files).install_command == expected


class TestDetectOnDisk:
    def test_detect_cli_reports_json_for_a_project_directory(self, capsys):
        project = FIXTURES / "vite_project"

        code = wps.main(["detect", "--repo", str(project)])

        report = json.loads(capsys.readouterr().out)
        assert code == 0
        assert (
            report["dev_command"]
            == "npm run dev -- --port {port} --strictPort --host 127.0.0.1"
        )
        assert report["install_command"] == "npm ci"
        assert report["needs_command"] is False


class TestWindows:
    @pytest.mark.parametrize(
        "argv",
        [
            ["detect"],
            ["start"],
            ["install"],
            ["find"],
            ["stop"],
            ["config", "set", "--cmd", "serve {port}"],
        ],
        ids=lambda argv: " ".join(argv[:2]),
    )
    def test_windows_exits_non_zero_and_starts_nothing(self, capsys, main_repo, argv):
        def refuse(*_args):
            raise AssertionError("nothing may run on Windows")

        runtime = wps.Runtime(spawn=refuse, run_install=refuse, kill_group=refuse)

        code = wps.main(
            [*argv, "--repo", str(main_repo)], platform="win32", runtime=runtime
        )

        captured = capsys.readouterr()
        assert code != 0
        assert "not supported yet" in captured.err
        assert captured.out == ""
        assert not wps.paths(main_repo).config.exists()

    def test_the_platform_defaults_to_sys_platform(
        self, monkeypatch, capsys, main_repo
    ):
        monkeypatch.setattr(sys, "platform", "win32")

        code = wps.main(["detect", "--repo", str(main_repo)])

        captured = capsys.readouterr()
        assert code != 0
        assert "not supported yet" in captured.err
        assert captured.out == ""


class TestConfig:
    def test_a_command_without_a_port_placeholder_is_refused_and_nothing_is_written(
        self, main_repo, capsys
    ):
        code = wps.main(
            ["config", "set", "--repo", str(main_repo), "--cmd", "npm run dev"]
        )

        captured = capsys.readouterr()
        assert code != 0
        assert "{port}" in captured.err
        assert not wps.paths(main_repo).config.exists()

    def test_a_refused_command_leaves_a_valid_saved_config_untouched(self, main_repo):
        repo = str(main_repo)
        wps.main(["config", "set", "--repo", repo, "--cmd", "serve {port}"])
        config = wps.paths(main_repo).config
        before = config.read_text()

        code = wps.main(["config", "set", "--repo", repo, "--cmd", "npm run dev"])

        assert code != 0
        assert config.read_text() == before

    def test_a_saved_command_and_timeout_are_read_back(self, main_repo):
        wps.main(
            [
                "config",
                "set",
                "--repo",
                str(main_repo),
                "--cmd",
                "serve {port}",
                "--timeout",
                "30",
            ]
        )

        assert wps.load_config(wps.paths(main_repo)) == {
            "dev_command": "serve {port}",
            "start_timeout_s": 30,
        }

    def test_setting_one_key_keeps_the_other(self, main_repo):
        repo = str(main_repo)
        wps.main(["config", "set", "--repo", repo, "--cmd", "serve {port}"])
        wps.main(["config", "set", "--repo", repo, "--timeout", "5"])

        config = wps.load_config(wps.paths(main_repo))
        assert config["dev_command"] == "serve {port}"
        assert config["start_timeout_s"] == 5

    @pytest.mark.parametrize("timeout", ["0", "-3"])
    def test_a_timeout_below_one_second_is_refused(self, main_repo, capsys, timeout):
        code = wps.main(
            ["config", "set", "--repo", str(main_repo), "--timeout", timeout]
        )

        assert code != 0
        assert "timeout" in capsys.readouterr().err
        assert not wps.paths(main_repo).config.exists()

    def test_config_set_needs_something_to_set(self, main_repo, capsys):
        code = wps.main(["config", "set", "--repo", str(main_repo)])

        assert code != 0
        assert "--cmd" in capsys.readouterr().err

    def test_an_unreadable_config_is_reported_not_ignored(self, main_repo, capsys):
        config = wps.paths(main_repo).config
        config.parent.mkdir(parents=True)
        config.write_text("{not json")

        code = wps.main(["config", "set", "--repo", str(main_repo), "--timeout", "5"])

        assert code != 0
        assert str(config) in capsys.readouterr().err


class TestPaths:
    def test_config_is_shared_and_state_is_per_worktree(self, main_repo, worktrees):
        one, two = worktrees
        main_paths, one_paths, two_paths = (wps.paths(p) for p in (main_repo, one, two))

        assert one_paths.config == two_paths.config == main_paths.config
        assert main_paths.config == main_repo / ".git" / "web-prototype" / "config.json"
        assert len({main_paths.state, one_paths.state, two_paths.state}) == 3
        for p in (one_paths, two_paths):
            assert (main_repo / ".git" / "worktrees") in p.state.parents

    def test_a_command_saved_from_one_worktree_is_read_from_another(self, worktrees):
        one, two = worktrees
        wps.main(
            [
                "config",
                "set",
                "--repo",
                str(one),
                "--cmd",
                "python3 -m http.server {port}",
            ]
        )

        assert (
            wps.load_config(wps.paths(two))["dev_command"]
            == "python3 -m http.server {port}"
        )

    def test_outside_a_git_repository_is_a_clear_error(self, tmp_path, capsys):
        plain = tmp_path / "plain"
        plain.mkdir()

        code = wps.main(
            ["config", "set", "--repo", str(plain), "--cmd", "serve {port}"]
        )

        assert code != 0
        assert "not a git repository" in capsys.readouterr().err


# --- starting a server -------------------------------------------------------


def _serve_cmd(*extra: str) -> str:
    """A dev command that serves HTTP on the port the script passes."""
    return " ".join(
        [shlex.quote(sys.executable), shlex.quote(str(SERVE)), "{port}", *extra]
    )


def _cli(*args: str) -> subprocess.CompletedProcess:
    """Run the script as the skill does. A separate process means the server it
    starts is reparented when the script exits, never a zombie of the test run."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _server_pids(*repos: Path) -> list[int]:
    pids = []
    for repo in repos:
        state = wps.paths(repo).state
        if state.exists():
            pids.append(json.loads(state.read_text())["pid"])
    return pids


@pytest.fixture
def reaper():
    """Kill the process group of every server a test leaves behind, reading the
    pid from the state file directly so cleanup does not rely on `stop`."""
    repos: list[Path] = []
    yield repos
    for pid in _server_pids(*repos):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)


def _alive(pid: int) -> bool:
    """True while `pid` runs. A zombie counts as gone: where PID 1 does not reap
    orphans (a container), a killed server stays a zombie, and `os.kill(pid, 0)`
    still succeeds for it."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    ps = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    )
    stat = ps.stdout.strip()
    return bool(stat) and not stat.startswith("Z")


def _wait_until(predicate, seconds: float = 5.0) -> bool:
    """Poll `predicate` until it is true or `seconds` pass; return its last answer."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return bool(predicate())


def _kill_quietly(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signal.SIGKILL)


def _dead_pid() -> int:
    """The pid of a process that has exited and been reaped."""
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


def _read_pid(pid_file: Path) -> int:
    """The pid a fixture server wrote, waiting for the file rather than assuming it."""
    if not _wait_until(lambda: pid_file.exists() and pid_file.read_text().strip()):
        pytest.fail(f"{pid_file} was not written with a pid within 5 s")
    return int(pid_file.read_text())


def _fetch(url: str) -> int:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=5) as response:
        return response.status


class FakeProc:
    def __init__(self, pid: int, exit_code: int | None = None):
        self.pid = pid
        self.exit_code = exit_code

    def poll(self):
        return self.exit_code

    def wait(self, timeout=None):
        return self.exit_code


class FakeWorld:
    """Injected process control, polling, and time: nothing real starts and no
    real time passes. `answers_after` is the fake second the URL starts to answer."""

    def __init__(self, answers_after=0.0, procs=None, ports=(41001, 41002, 41003)):
        self.now = 0.0
        self.answers_after = answers_after
        self.procs = list(procs or [FakeProc(900)])
        self.ports = list(ports)
        self.spawned: list[tuple[str, Path]] = []
        self.killed: list[int] = []
        self.polled: list[str] = []
        self.log_texts: list[str] = []
        self.silent_ports: set[int] = set()
        self.spawned_procs: list[FakeProc] = []
        self.dies_when_time_passes: dict[int, int] = {}  # pid -> exit code

    def runtime(self) -> wps.Runtime:
        return wps.Runtime(
            http_get=self._http_get,
            spawn=self._spawn,
            kill_group=self.killed.append,
            pick_port=lambda: self.ports.pop(0),
            clock=lambda: self.now,
            sleep=self._sleep,
            start_time=lambda pid: START_EPOCH,
            listener_groups=lambda port: None,
        )

    def _http_get(self, url):
        self.polled.append(url)
        if int(url.rsplit(":", 1)[1]) in self.silent_ports:
            return False
        return self.now >= self.answers_after

    def _spawn(self, command, cwd, log):
        self.spawned.append((command, cwd))
        log.parent.mkdir(parents=True, exist_ok=True)
        text = self.log_texts.pop(0) if self.log_texts else ""
        log.write_text(text)
        proc = self.procs.pop(0)
        self.spawned_procs.append(proc)
        return proc

    def _sleep(self, seconds):
        self.now += seconds
        for proc in self.spawned_procs:
            if proc.pid in self.dies_when_time_passes:
                proc.exit_code = self.dies_when_time_passes[proc.pid]


def _configured(repo: Path, *args: str) -> None:
    assert wps.main(["config", "set", "--repo", str(repo), *args]) == 0


@posix_only
class TestStart:
    def test_the_url_is_reported_only_after_the_server_answers(self, main_repo, reaper):
        reaper.append(main_repo)
        _configured(main_repo, "--cmd", _serve_cmd())

        result = _cli("start", "--repo", str(main_repo))

        assert result.returncode == 0, result.stderr
        lines = result.stdout.splitlines()
        waiting = next(
            i for i, line in enumerate(lines) if "waiting up to 120 s" in line
        )
        url_line = next(
            i
            for i, line in enumerate(lines)
            if re.fullmatch(r"http://localhost:\d+", line)
        )
        assert waiting < url_line
        url = lines[url_line]
        assert _fetch(url) == 200
        state = json.loads(wps.paths(main_repo).state.read_text())
        assert state["url"] == url
        assert url.endswith(f":{state['port']}")

    def test_a_real_server_that_exits_before_listening_is_a_failure_with_its_log(
        self, main_repo
    ):
        _configured(main_repo, "--cmd", _serve_cmd("--exit", "3"))

        result = _cli("start", "--repo", str(main_repo))

        assert result.returncode != 0
        assert "refusing to listen" in result.stderr
        assert not re.search(r"localhost:\d+", result.stdout)
        found = _cli("find", "--repo", str(main_repo))
        assert found.returncode != 0
        assert "no server running" in found.stdout

    def test_a_server_that_answers_too_late_is_stopped_and_reported(
        self, main_repo, reaper, tmp_path
    ):
        reaper.append(main_repo)
        pid_file = tmp_path / "server.pid"
        child_file = tmp_path / "child.pid"
        slow = _serve_cmd(
            "--delay",
            "30",
            "--pid-file",
            str(pid_file),
            "--child-pid-file",
            str(child_file),
        )
        _configured(main_repo, "--cmd", slow, "--timeout", "5")

        result = _cli("start", "--repo", str(main_repo))

        assert result.returncode != 0
        assert "did not answer within 5 s" in result.stderr
        assert not re.search(r"localhost:\d+", result.stdout)
        server_pid = _read_pid(pid_file)
        child_pid = _read_pid(child_file)
        try:
            assert child_pid != server_pid
            assert _wait_until(lambda: not _alive(server_pid))
            assert _wait_until(lambda: not _alive(child_pid))
        finally:
            _kill_quietly(child_pid)
        assert not wps.paths(main_repo).state.exists()

    def test_the_start_timeout_comes_from_the_config(self, main_repo, capsys):
        _configured(main_repo, "--cmd", "serve {port}", "--timeout", "2")
        world = FakeWorld(answers_after=4.0)

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        captured = capsys.readouterr()
        assert code != 0
        assert "waiting up to 2 s" in captured.out
        assert "did not answer within 2 s" in captured.err
        assert 2.0 <= world.now < 3.0
        assert world.killed == [900]

    def test_the_default_timeout_is_120_seconds(self, main_repo, capsys):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(answers_after=0.0)

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code == 0
        assert "waiting up to 120 s" in capsys.readouterr().out

    def test_the_chosen_port_replaces_every_placeholder(self, main_repo, capsys):
        _configured(main_repo, "--cmd", "serve {port} --public {port}")
        world = FakeWorld()

        wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert world.spawned == [("serve 41001 --public 41001", main_repo.resolve())]
        assert "http://localhost:41001" in capsys.readouterr().out

    def test_a_script_with_no_known_port_form_asks_for_a_command_and_starts_nothing(
        self, main_repo, capsys
    ):
        (main_repo / "package.json").write_text(
            json.dumps({"scripts": {"dev": "node server.js"}})
        )
        world = FakeWorld()

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        captured = capsys.readouterr()
        assert code == wps.EXIT_NEEDS_COMMAND
        assert world.spawned == []
        assert "{port}" in captured.err
        assert "for example" in captured.err
        assert "config set --cmd" in captured.err

    def test_a_script_that_already_sets_a_port_exits_3_and_starts_nothing(
        self, main_repo, capsys
    ):
        (main_repo / "package.json").write_text(
            _pkg(dev="PORT=3000 react-scripts start")
        )
        world = FakeWorld()

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        captured = capsys.readouterr()
        assert code == wps.EXIT_NEEDS_COMMAND
        assert world.spawned == []
        assert "already sets a port" in captured.err
        assert "config set --cmd" in captured.err

    @pytest.mark.parametrize("timeout", [0, "5", True, 1.5])
    def test_a_hand_edited_start_timeout_that_is_not_whole_seconds_is_refused(
        self, main_repo, capsys, timeout
    ):
        config = wps.paths(main_repo).config
        config.parent.mkdir(parents=True)
        config.write_text(
            json.dumps({"dev_command": "serve {port}", "start_timeout_s": timeout})
        )
        world = FakeWorld()

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code != 0
        assert world.spawned == []
        assert "start_timeout_s" in capsys.readouterr().err

    def test_a_hand_edited_config_command_without_a_port_is_refused(
        self, main_repo, capsys
    ):
        config = wps.paths(main_repo).config
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"dev_command": "npm run dev"}))
        world = FakeWorld()

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code != 0
        assert world.spawned == []
        assert "{port}" in capsys.readouterr().err

    def test_a_detected_command_is_used_when_nothing_is_configured(self, main_repo):
        (main_repo / "package.json").write_text(
            json.dumps({"scripts": {"dev": "vite"}})
        )
        world = FakeWorld()

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code == 0
        assert (
            world.spawned[0][0]
            == "npm run dev -- --port 41001 --strictPort --host 127.0.0.1"
        )

    def test_a_server_that_exits_early_is_reported_without_waiting_for_the_timeout(
        self, main_repo, capsys
    ):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(answers_after=1e9, procs=[FakeProc(901, exit_code=3)])
        world.log_texts = ["boom: something broke\n"]

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        captured = capsys.readouterr()
        assert code != 0
        assert "exited (code 3) before answering" in captured.err
        assert "boom: something broke" in captured.err
        assert world.now == 0.0

    def test_the_log_tail_is_the_last_40_lines(self, main_repo, capsys):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(answers_after=1e9, procs=[FakeProc(901, exit_code=1)])
        world.log_texts = ["".join(f"line {n}\n" for n in range(1, 101))]

        wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        err = capsys.readouterr().err
        assert "line 100" in err
        assert "line 61" in err
        assert "line 60\n" not in err


@posix_only
class TestBindRace:
    BIND_RACE_LOG = "Error: listen EADDRINUSE: address already in use :::41001\n"

    def test_a_lost_port_race_is_retried_once_on_a_new_port(self, main_repo, capsys):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(procs=[FakeProc(901, exit_code=1), FakeProc(902)])
        world.log_texts = [self.BIND_RACE_LOG, ""]
        world.silent_ports = {41001}

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code == 0
        assert [c for c, _ in world.spawned] == ["serve 41001", "serve 41002"]
        assert "http://localhost:41002" in capsys.readouterr().out
        assert world.killed == [901]

    @pytest.mark.parametrize(
        "log",
        [
            "Error: listen EADDRINUSE: address already in use :::41001\n",
            "Error: listen EADDRINUSE: address already in use 127.0.0.1:41001\n",
            "Something is already running on port 41001.\n",
            "Error: Port 41001 is already in use\n",
            "OSError: [Errno 98] Address already in use\n",
            "OSError: [Errno 48] Address already in use\n",
            "12:30:45 listen EADDRINUSE: address already in use :::41001\n",
        ],
    )
    def test_a_log_that_says_the_chosen_port_was_taken_is_a_lost_race(self, log):
        assert wps.log_shows_lost_port_race(log, 41001)

    @pytest.mark.parametrize(
        "log",
        [
            "Port 24678 is in use, trying another one...\n",
            "Error: listen EADDRINUSE: address already in use :::24678\n",
            "Something is already running on port 3000.\n",
            "TypeError: cannot read properties of undefined\n",
            "",
        ],
    )
    def test_a_log_about_another_port_or_another_failure_is_not_a_lost_race(self, log):
        assert not wps.log_shows_lost_port_race(log, 41001)

    def test_react_scripts_losing_the_race_is_retried(self, main_repo, capsys):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(procs=[FakeProc(901, exit_code=1), FakeProc(902)])
        world.log_texts = ["Something is already running on port 41001.\n", ""]
        world.silent_ports = {41001}

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code == 0
        assert [c for c, _ in world.spawned] == ["serve 41001", "serve 41002"]

    def test_a_secondary_port_message_does_not_cause_a_retry(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(answers_after=1e9, procs=[FakeProc(901, exit_code=1)])
        world.log_texts = ["Port 24678 is in use, trying another one...\nboom\n"]

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code != 0
        assert len(world.spawned) == 1

    def test_a_second_lost_race_is_a_failure(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(
            answers_after=1e9,
            procs=[FakeProc(901, exit_code=1), FakeProc(902, exit_code=1)],
        )
        world.log_texts = [self.BIND_RACE_LOG, self.BIND_RACE_LOG]

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code != 0
        assert len(world.spawned) == 2

    def test_any_other_early_exit_is_not_retried(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(answers_after=1e9, procs=[FakeProc(901, exit_code=1)])
        world.log_texts = ["TypeError: cannot read properties of undefined\n"]

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code != 0
        assert len(world.spawned) == 1

    def test_a_stranger_answering_on_the_port_is_not_taken_for_the_server(
        self, main_repo, capsys
    ):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(procs=[FakeProc(901), FakeProc(902)])
        world.log_texts = [self.BIND_RACE_LOG, ""]
        world.dies_when_time_passes = {901: 1}  # the stranger answers at once

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code == 0
        assert [c for c, _ in world.spawned] == ["serve 41001", "serve 41002"]
        assert capsys.readouterr().out.splitlines()[-1] == "http://localhost:41002"
        assert world.killed == [901]

    def test_a_real_stranger_holding_the_port_is_not_taken_for_the_server(
        self, main_repo, stranger, capsys
    ):
        _, stranger_url = stranger
        held_port = int(stranger_url.rsplit(":", 1)[1])
        free_port = _free_port()
        ports = iter([held_port, free_port])
        spawned: list[subprocess.Popen] = []

        def spawn(command, cwd, log):
            spawned.append(wps.spawn_process(command, cwd, log))
            return spawned[-1]

        _configured(main_repo, "--cmd", _serve_cmd())

        def sleep(seconds):
            # Before the stranger's answer is confirmed, wait for the losing
            # server to exit, so a loaded machine cannot make the stranger pass.
            if seconds == wps.ANSWER_CONFIRM_S and len(spawned) == 1:
                spawned[0].wait(timeout=30)
            else:
                time.sleep(seconds)

        rt = wps.Runtime(pick_port=lambda: next(ports), spawn=spawn, sleep=sleep)
        try:
            code = wps.main(["start", "--repo", str(main_repo)], runtime=rt)
            out = capsys.readouterr().out
        finally:
            for proc in spawned:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()

        assert code == 0
        assert len(spawned) == 2
        assert out.splitlines()[-1] == f"http://localhost:{free_port}"
        assert str(held_port) not in out.splitlines()[-1]

    def test_the_retry_works_against_a_real_server(self, main_repo, reaper, tmp_path):
        reaper.append(main_repo)
        marker = tmp_path / "raced"
        _configured(main_repo, "--cmd", _serve_cmd("--bind-race-once", str(marker)))

        result = _cli("start", "--repo", str(main_repo))

        assert result.returncode == 0, result.stderr
        assert marker.exists()
        assert _fetch(result.stdout.splitlines()[-1]) == 200


@posix_only
class TestServersCoexist:
    def test_two_worktrees_run_two_servers_beside_an_occupied_port(
        self, worktrees, reaper
    ):
        one, two = worktrees
        reaper.append(one)
        _configured(one, "--cmd", _serve_cmd())
        spawned: list[subprocess.Popen] = []

        def spawn(command, cwd, log):
            spawned.append(wps.spawn_process(command, cwd, log))
            return spawned[-1]

        with socket.socket() as holder:
            holder.bind(("127.0.0.1", 0))
            holder.listen()
            held_port = holder.getsockname()[1]
            # The second start is offered the held port first, as a race would.
            offers = iter([held_port, _free_port()])
            rt = wps.Runtime(pick_port=lambda: next(offers), spawn=spawn)

            first = _cli("start", "--repo", str(one))
            try:
                second_code = wps.main(["start", "--repo", str(two)], runtime=rt)
                second_url = json.loads(wps.paths(two).state.read_text())["url"]
                urls = [first.stdout.splitlines()[-1], second_url]
                answers = [_fetch(u) for u in urls]
            finally:
                for proc in spawned:
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()

        assert first.returncode == 0, first.stderr
        assert second_code == 0
        assert len(spawned) == 2  # the held port was tried and lost
        ports = [int(u.rsplit(":", 1)[1]) for u in urls]
        assert len(set(ports)) == 2
        assert held_port not in ports
        assert answers == [200, 200]

    def test_the_saved_command_runs_from_a_second_worktree_and_every_checkout_stays_clean(
        self, main_repo, worktrees, reaper
    ):
        one, two = worktrees
        reaper.append(two)
        _configured(one, "--cmd", _serve_cmd())

        result = _cli("start", "--repo", str(two))

        assert result.returncode == 0, result.stderr
        state = json.loads(wps.paths(two).state.read_text())
        assert str(SERVE) in state["command"]
        for checkout in (main_repo, one, two):
            assert _git(checkout, "status", "--porcelain") == ""


# --- installing dependencies --------------------------------------------------


class FakeInstaller:
    """A stand-in for the install runner: returns scripted (exit code, output)
    results and records what it was asked to run and what the marker said then."""

    def __init__(self, repo: Path, *results: tuple[int, str]):
        self.repo = repo
        self.results = list(results)
        self.commands: list[str] = []
        self.marker_during_run: list[str | None] = []

    def runtime(self) -> wps.Runtime:
        return wps.Runtime(run_install=self._run)

    def _run(self, command: str, cwd: Path) -> tuple[int, str]:
        self.commands.append(command)
        marker = wps.paths(self.repo).install_marker
        self.marker_during_run.append(
            marker.read_text().split()[0] if marker.exists() else None
        )
        return self.results.pop(0)


def _with_lockfile(repo: Path, lockfile: str = "package-lock.json") -> None:
    (repo / lockfile).write_text("{}\n")


class TestInstall:
    def test_the_marker_follows_the_install_result(self, main_repo):
        _with_lockfile(main_repo)
        installer = FakeInstaller(
            main_repo, (1, "npm ERR! it broke\n"), (0, "added 3 packages\n")
        )
        repo = str(main_repo)

        first = wps.main(["install", "--repo", repo], runtime=installer.runtime())
        after_first = wps.install_state(wps.paths(main_repo), main_repo)
        second = wps.main(["install", "--repo", repo], runtime=installer.runtime())
        after_second = wps.install_state(wps.paths(main_repo), main_repo)

        assert first != 0
        assert after_first is wps.InstallState.INCOMPLETE
        assert second == 0
        assert after_second is wps.InstallState.COMPLETE
        assert installer.commands == ["npm ci", "npm ci"]

    def test_the_marker_reads_incomplete_while_the_install_runs(self, main_repo):
        _with_lockfile(main_repo)
        installer = FakeInstaller(main_repo, (0, ""))

        wps.main(["install", "--repo", str(main_repo)], runtime=installer.runtime())

        assert installer.marker_during_run == ["incomplete"]

    def test_a_failed_install_shows_the_output_tail_and_a_progress_line(
        self, main_repo, capsys
    ):
        _with_lockfile(main_repo, "yarn.lock")
        output = "".join(f"out {n}\n" for n in range(1, 101))
        installer = FakeInstaller(main_repo, (2, output))

        code = wps.main(
            ["install", "--repo", str(main_repo)], runtime=installer.runtime()
        )

        captured = capsys.readouterr()
        assert code != 0
        assert "installing dependencies: yarn install --frozen-lockfile" in captured.out
        assert "out 100" in captured.err
        assert "out 61" in captured.err
        assert "out 60\n" not in captured.err
        assert "exit code 2" in captured.err

    def test_a_successful_install_stays_quiet_about_the_output(self, main_repo, capsys):
        _with_lockfile(main_repo)
        installer = FakeInstaller(main_repo, (0, "lots of noise\n"))

        code = wps.main(
            ["install", "--repo", str(main_repo)], runtime=installer.runtime()
        )

        captured = capsys.readouterr()
        assert code == 0
        assert "lots of noise" not in captured.out + captured.err

    def test_no_lockfile_means_nothing_to_install_and_a_complete_marker(
        self, main_repo, capsys
    ):
        installer = FakeInstaller(main_repo)

        code = wps.main(
            ["install", "--repo", str(main_repo)], runtime=installer.runtime()
        )

        assert code == 0
        assert installer.commands == []
        assert "nothing to install" in capsys.readouterr().out
        assert (
            wps.install_state(wps.paths(main_repo), main_repo)
            is wps.InstallState.COMPLETE
        )

    def test_no_marker_means_install_never_ran(self, main_repo):
        assert wps.install_state(wps.paths(main_repo), main_repo) is None

    def test_a_command_past_its_timeout_is_stopped_with_its_children(self, tmp_path):
        pid_file = tmp_path / "child.pid"
        started = time.monotonic()

        code, output = wps.run_shell(
            f"sleep 30 & echo $! > {shlex.quote(str(pid_file))}; wait",
            tmp_path,
            timeout_s=2,
        )

        assert code == wps.TIMED_OUT_EXIT_CODE
        assert "timed out after 2 s" in output
        assert time.monotonic() - started < 15
        assert pid_file.exists(), "the shell never started its child"
        _assert_ends(int(pid_file.read_text()))

    def test_a_timeout_returns_though_a_process_outside_the_group_holds_the_pipe(
        self, tmp_path
    ):
        pid_file = tmp_path / "escaped.pid"
        escape = (
            "import os, sys, time; os.setsid();"
            "open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"
        )
        command = (
            f"{shlex.quote(sys.executable)} -c {shlex.quote(escape)} "
            f"{shlex.quote(str(pid_file))} & wait"
        )
        started = time.monotonic()
        try:
            code, output = wps.run_shell(command, tmp_path, timeout_s=2)

            assert code == wps.TIMED_OUT_EXIT_CODE
            assert "timed out after 2 s" in output
            assert time.monotonic() - started < 2 + wps.DRAIN_AFTER_KILL_S + 5
        finally:
            if pid_file.exists():
                with contextlib.suppress(ProcessLookupError, ValueError):
                    os.kill(int(pid_file.read_text()), signal.SIGKILL)

    def test_an_interrupted_install_stops_the_commands_it_started(self, tmp_path):
        pid_file = tmp_path / "child.pid"
        runner = subprocess.Popen(
            [
                sys.executable,
                "-c",
                (
                    # a runner started from a background job inherits an
                    # ignored SIGINT; answer it as a terminal's Ctrl-C would
                    "import signal; signal.signal(signal.SIGINT,"
                    " signal.default_int_handler);"
                    "import sys; sys.path.insert(0, sys.argv[1]);"
                    "import web_prototype_server as wps;"
                    "wps.run_shell(sys.argv[2], sys.argv[3], timeout_s=60)"
                ),
                str(SCRIPTS_DIR),
                f"sleep 30 & echo $! > {shlex.quote(str(pid_file))}; wait",
                str(tmp_path),
            ],
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                if pid_file.exists() and pid_file.read_text().strip():
                    break
                time.sleep(0.1)
            child = int(pid_file.read_text())

            runner.send_signal(signal.SIGINT)

            assert runner.wait(timeout=10) != 0
            _assert_ends(child)
        finally:
            if runner.poll() is None:
                runner.kill()
                runner.wait(timeout=10)

    def test_the_default_runner_reports_the_exit_code_and_both_output_streams(
        self, tmp_path
    ):
        code, output = wps.run_shell("echo to-out; echo to-err >&2; exit 7", tmp_path)

        assert code == 7
        assert "to-out" in output
        assert "to-err" in output

    def test_install_writes_nothing_a_checkout_shows(self, main_repo, worktrees):
        one, _ = worktrees
        _with_lockfile(one)
        installer = FakeInstaller(one, (0, ""))

        wps.main(["install", "--repo", str(one)], runtime=installer.runtime())

        assert _git(main_repo, "status", "--porcelain") == ""
        assert (
            _git(one, "status", "--porcelain") == "?? package-lock.json"
        )  # the test's own input
        assert wps.install_state(wps.paths(one), one) is wps.InstallState.COMPLETE


# --- finding and stopping ------------------------------------------------------


def _write_state(repo: Path, **fields) -> Path:
    where = wps.paths(repo)
    where.state_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "pid": 777,
        "port": 41500,
        "url": "http://localhost:41500",
        "command": "serve",
        "start_epoch": START_EPOCH,
    }
    where.state.write_text(json.dumps({**state, **fields}))
    return where.state


def _pid_lives(pid: int) -> bool:
    """True while `pid` is a process that is not a zombie."""
    stat = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return bool(stat) and not stat.startswith("Z")


def _assert_ends(pid: int) -> None:
    for _ in range(100):
        if not _pid_lives(pid):
            return
        time.sleep(0.1)
    raise AssertionError(f"process {pid} still runs")


def _runtime(
    *, alive=True, answers=True, killed=None, start_time=START_EPOCH, groups=None
) -> wps.Runtime:
    return wps.Runtime(
        leader_alive=lambda pid: alive,
        start_time=lambda pid: start_time,
        http_get=lambda url: answers,
        kill_group=(killed if killed is not None else []).append,
        listener_groups=lambda port: groups,
    )


@posix_only
class TestFind:
    def test_find_reports_the_url_of_a_running_server(self, main_repo, reaper):
        reaper.append(main_repo)
        _configured(main_repo, "--cmd", _serve_cmd())
        started = _cli("start", "--repo", str(main_repo))
        assert started.returncode == 0, started.stderr

        found = _cli("find", "--repo", str(main_repo))

        assert found.returncode == 0, found.stderr
        assert found.stdout.strip() == started.stdout.splitlines()[-1]

    def test_find_reports_no_server_when_nothing_was_started(self, main_repo, capsys):
        code = wps.main(["find", "--repo", str(main_repo)], runtime=_runtime())

        assert code != 0
        assert "no server running" in capsys.readouterr().out

    def test_a_dead_process_is_reported_as_no_server_and_its_state_is_removed(
        self, main_repo, capsys
    ):
        state = _write_state(main_repo)

        code = wps.main(
            ["find", "--repo", str(main_repo)], runtime=_runtime(alive=False)
        )

        assert code != 0
        assert "no server running" in capsys.readouterr().out
        assert not state.exists()

    def test_a_server_killed_behind_the_scripts_back_is_stale(self, main_repo, reaper):
        reaper.append(main_repo)
        _configured(main_repo, "--cmd", _serve_cmd())
        assert _cli("start", "--repo", str(main_repo)).returncode == 0
        pid = _server_pids(main_repo)[0]
        os.killpg(pid, signal.SIGKILL)
        assert _wait_until(lambda: not _alive(pid))

        found = _cli("find", "--repo", str(main_repo))

        assert found.returncode != 0
        assert "no server running" in found.stdout
        assert not wps.paths(main_repo).state.exists()

    def test_a_live_process_that_does_not_answer_is_not_a_server_and_is_left_alone(
        self, main_repo, capsys
    ):
        state = _write_state(main_repo)
        killed: list[int] = []

        code = wps.main(
            ["find", "--repo", str(main_repo)],
            runtime=_runtime(answers=False, killed=killed),
        )

        out = capsys.readouterr().out
        assert code != 0
        assert "no server answering" in out
        assert "stop" in out
        assert state.exists()
        assert killed == []

    def test_a_corrupt_state_file_is_discarded(self, main_repo):
        where = wps.paths(main_repo)
        where.state_dir.mkdir(parents=True)
        where.state.write_text("{not json")

        code = wps.main(["find", "--repo", str(main_repo)], runtime=_runtime())

        assert code != 0
        assert not where.state.exists()


@posix_only
class TestStop:
    def test_stop_ends_the_whole_process_group_and_find_then_reports_no_server(
        self, main_repo, reaper, tmp_path
    ):
        reaper.append(main_repo)
        pid_file = tmp_path / "server.pid"
        child_file = tmp_path / "child.pid"
        serve = _serve_cmd(
            "--pid-file", str(pid_file), "--child-pid-file", str(child_file)
        )
        _configured(main_repo, "--cmd", serve)
        assert _cli("start", "--repo", str(main_repo)).returncode == 0
        server_pid = _read_pid(pid_file)
        child_pid = _read_pid(child_file)
        leader_pid = _server_pids(main_repo)[0]
        assert child_pid not in (
            leader_pid,
            server_pid,
        )  # a real group, not one process

        try:
            stopped = _cli("stop", "--repo", str(main_repo))
            found = _cli("find", "--repo", str(main_repo))

            assert stopped.returncode == 0, stopped.stderr
            assert _wait_until(lambda: not _alive(server_pid))
            assert _wait_until(lambda: not _alive(leader_pid))
            assert _wait_until(lambda: not _alive(child_pid))
        finally:
            _kill_quietly(child_pid)
        assert found.returncode != 0
        assert "no server running" in found.stdout
        assert not wps.paths(main_repo).state.exists()

    @pytest.mark.parametrize("pid", [0, 1, -5, "12", None, True])
    def test_a_state_file_with_an_unusable_pid_is_discarded_never_signalled(
        self, main_repo, pid
    ):
        state = _write_state(main_repo, pid=pid)
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)], runtime=_runtime(killed=killed)
        )

        assert code == 0
        assert killed == []
        assert not state.exists()

    def test_stop_with_nothing_running_exits_zero(self, main_repo, capsys):
        code = wps.main(["stop", "--repo", str(main_repo)], runtime=_runtime())

        assert code == 0
        assert "no server running" in capsys.readouterr().out

    def test_stop_with_a_dead_process_clears_the_state_without_signalling(
        self, main_repo
    ):
        state = _write_state(main_repo)
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)],
            runtime=_runtime(alive=False, killed=killed),
        )

        assert code == 0
        assert killed == []
        assert not state.exists()

    def test_stop_signals_the_recorded_group(self, main_repo, capsys):
        state = _write_state(main_repo, pid=4242)
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)], runtime=_runtime(killed=killed)
        )

        assert code == 0
        assert killed == [4242]
        assert not state.exists()
        assert "stopped" in capsys.readouterr().out

    def test_stop_leaves_the_log_in_place(self, main_repo):
        _write_state(main_repo)
        log = wps.paths(main_repo).log
        log.write_text("server output\n")

        wps.main(["stop", "--repo", str(main_repo)], runtime=_runtime())

        assert log.read_text() == "server output\n"


@posix_only
class TestStartWhenAServerExists:
    def test_start_reports_the_running_server_and_spawns_nothing(
        self, main_repo, capsys
    ):
        _write_state(main_repo)
        world = FakeWorld()
        rt = wps.Runtime(
            leader_alive=lambda pid: True,
            start_time=lambda pid: START_EPOCH,
            http_get=lambda url: True,
            spawn=world._spawn,
        )

        code = wps.main(["start", "--repo", str(main_repo)], runtime=rt)

        out = capsys.readouterr().out
        assert code == 0
        assert out.splitlines()[-1] == "http://localhost:41500"
        assert world.spawned == []

    def test_start_refuses_while_an_old_server_is_alive_but_silent(
        self, main_repo, capsys
    ):
        _write_state(main_repo)
        world = FakeWorld()
        rt = wps.Runtime(
            leader_alive=lambda pid: True,
            start_time=lambda pid: START_EPOCH,
            http_get=lambda url: False,
            spawn=world._spawn,
        )

        code = wps.main(["start", "--repo", str(main_repo)], runtime=rt)

        assert code != 0
        assert "stop" in capsys.readouterr().err
        assert world.spawned == []

    def test_start_replaces_the_state_of_a_dead_server(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        _write_state(main_repo, pid=777)
        world = FakeWorld()
        rt = dataclasses.replace(world.runtime(), leader_alive=lambda pid: pid != 777)

        code = wps.main(["start", "--repo", str(main_repo)], runtime=rt)

        assert code == 0
        assert json.loads(wps.paths(main_repo).state.read_text())["pid"] == 900


@posix_only
class TestKillProcessGroup:
    @pytest.mark.parametrize("error", [ProcessLookupError, PermissionError])
    def test_a_group_that_is_already_gone_is_not_an_error(self, monkeypatch, error):
        calls: list[tuple[int, int]] = []
        gone = _dead_pid()

        def refuse(pid, sig):
            calls.append((pid, sig))
            raise error

        monkeypatch.setattr(os, "killpg", refuse)

        wps.kill_process_group(gone)

        assert calls == [(gone, signal.SIGKILL)]

    def test_a_group_that_only_holds_zombies_is_not_an_error(self, monkeypatch):
        """macOS answers EPERM, not ESRCH, for a group of zombies."""
        zombie = subprocess.Popen(["true"], start_new_session=True)
        try:
            assert _wait_until(lambda: not _alive(zombie.pid))

            calls: list[tuple[int, int]] = []

            def refuse(pid, sig):
                calls.append((pid, sig))
                raise PermissionError

            monkeypatch.setattr(os, "killpg", refuse)

            wps.kill_process_group(zombie.pid)

            assert calls == [(zombie.pid, signal.SIGKILL)]
        finally:
            zombie.wait()

    def test_permission_denied_for_a_group_with_live_members_is_a_failure(
        self, monkeypatch
    ):
        leader = subprocess.Popen(["sleep", "30"], start_new_session=True)
        real_killpg = os.killpg

        def refuse(pid, sig):
            raise PermissionError

        try:
            monkeypatch.setattr(os, "killpg", refuse)

            with pytest.raises(wps.ScriptError, match=str(leader.pid)):
                wps.kill_process_group(leader.pid)
        finally:
            real_killpg(leader.pid, signal.SIGKILL)
            leader.wait()

    def test_stop_keeps_the_state_and_does_not_claim_success_when_signalling_is_denied(
        self, main_repo, monkeypatch, capsys
    ):
        leader = subprocess.Popen(["sleep", "30"], start_new_session=True)
        real_killpg = os.killpg
        try:
            state = _write_state(
                main_repo,
                pid=leader.pid,
                start_epoch=wps.process_start_epoch(leader.pid),
            )

            def refuse(pid, sig):
                raise PermissionError

            monkeypatch.setattr(os, "killpg", refuse)
            code = wps.main(
                ["stop", "--repo", str(main_repo)],
                runtime=wps.Runtime(http_get=lambda url: True),
            )
        finally:
            real_killpg(leader.pid, signal.SIGKILL)
            leader.wait()

        captured = capsys.readouterr()
        assert code != 0
        assert "stopped" not in captured.out
        assert str(leader.pid) in captured.err
        assert state.exists()

    def test_it_ends_the_leader_and_its_children(self, tmp_path):
        marker = tmp_path / "child.pid"
        shell = subprocess.Popen(
            f"sleep 30 & echo $! > {marker}; wait", shell=True, start_new_session=True
        )
        try:
            child = _read_pid(marker)

            wps.kill_process_group(shell.pid)

            assert _wait_until(lambda: not _alive(child))
        finally:
            wps.kill_process_group(shell.pid)
            shell.wait()


@posix_only
class TestIsLiveGroupLeader:
    def test_a_group_leader_is_alive_until_it_dies(self):
        proc = subprocess.Popen(["sleep", "30"], start_new_session=True)
        try:
            assert wps.is_live_group_leader(proc.pid)
            os.killpg(proc.pid, signal.SIGKILL)
            assert _wait_until(lambda: not wps.is_live_group_leader(proc.pid))
        finally:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()

    def test_a_process_that_is_not_a_group_leader_is_not_ours(self):
        proc = subprocess.Popen(["sleep", "30"])  # shares this test run's group
        try:
            assert not wps.is_live_group_leader(proc.pid)
        finally:
            proc.kill()
            proc.wait()


@posix_only
class TestAliveHelper:
    def test_a_zombie_counts_as_gone_though_the_kernel_still_knows_its_pid(self):
        proc = subprocess.Popen(["true"])  # exits at once and stays unreaped
        try:
            assert _wait_until(
                lambda: (
                    subprocess.run(
                        ["ps", "-o", "stat=", "-p", str(proc.pid)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    .stdout.strip()
                    .startswith("Z")
                )
            )
            os.kill(proc.pid, 0)  # still answers: this is why `_alive` asks ps

            assert not _alive(proc.pid)
        finally:
            proc.wait()


@pytest.fixture
def stranger(main_repo):
    """A live server that is a process group leader but is not what the state file
    says it is: what a recorded pid becomes after a reboot reuses it."""
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, str(SERVE), str(port)], start_new_session=True
    )
    url = f"http://localhost:{port}"
    try:
        assert _wait_until(lambda: _answers(url)), "the stranger never answered"
        yield proc, url
    finally:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _answers(url: str) -> bool:
    try:
        return _fetch(url) == 200
    except OSError:
        return False


@posix_only
class TestPidReuse:
    """A recorded pid is trusted only while the process still has the start time
    recorded beside it. Otherwise it is somebody else's and is never signalled."""

    def _record(self, repo: Path, proc, url: str, start_epoch) -> None:
        _write_state(repo, pid=proc.pid, url=url, start_epoch=start_epoch)

    def test_stop_never_signals_a_live_leader_whose_start_time_differs(
        self, main_repo, stranger
    ):
        proc, url = stranger
        self._record(main_repo, proc, url, 1_000_000_000)

        stopped = _cli("stop", "--repo", str(main_repo))

        assert stopped.returncode == 0, stopped.stderr
        assert "no server running" in stopped.stdout
        assert _alive(proc.pid)
        assert _answers(url)
        assert not wps.paths(main_repo).state.exists()

    def test_find_reports_no_server_for_a_reused_pid_and_removes_the_state(
        self, main_repo, stranger
    ):
        proc, url = stranger
        self._record(main_repo, proc, url, 1_000_000_000)

        found = _cli("find", "--repo", str(main_repo))

        assert found.returncode != 0
        assert "no server running" in found.stdout
        assert url not in found.stdout
        assert not wps.paths(main_repo).state.exists()

    def test_start_replaces_the_state_of_a_reused_pid_and_leaves_the_stranger_alone(
        self, main_repo, stranger, reaper
    ):
        reaper.append(main_repo)
        proc, url = stranger
        self._record(main_repo, proc, url, 1_000_000_000)
        _configured(main_repo, "--cmd", _serve_cmd())

        started = _cli("start", "--repo", str(main_repo))

        assert started.returncode == 0, started.stderr
        assert started.stdout.splitlines()[-1] != url
        assert _alive(proc.pid)
        assert _server_pids(main_repo)[0] != proc.pid

    def test_a_state_without_a_start_time_is_not_trusted(self, main_repo, stranger):
        proc, url = stranger
        where = wps.paths(main_repo)
        where.state_dir.mkdir(parents=True)
        where.state.write_text(json.dumps({"pid": proc.pid, "url": url}))

        stopped = _cli("stop", "--repo", str(main_repo))

        assert stopped.returncode == 0, stopped.stderr
        assert _alive(proc.pid)


class TestIdentityRules:
    """The identity rules over injected process facts, with no real process."""

    @pytest.mark.parametrize(
        "start_time", [START_EPOCH, START_EPOCH + 2, START_EPOCH - 2]
    )
    def test_a_start_time_within_the_tolerance_is_the_same_process(
        self, main_repo, start_time
    ):
        _write_state(main_repo, pid=4242)
        killed: list[int] = []

        wps.main(
            ["stop", "--repo", str(main_repo)],
            runtime=_runtime(killed=killed, start_time=start_time),
        )

        assert killed == [4242]

    @pytest.mark.parametrize("start_time", [START_EPOCH + 3, START_EPOCH - 3])
    def test_any_other_start_time_is_a_stranger(self, main_repo, start_time):
        state = _write_state(main_repo, pid=4242)
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)],
            runtime=_runtime(killed=killed, start_time=start_time),
        )

        assert code == 0
        assert killed == []
        assert not state.exists()

    @pytest.mark.parametrize("own", ["pid", "group"])
    def test_this_scripts_own_process_and_group_are_never_signalled(
        self, main_repo, own
    ):
        if own == "group" and os.getpgrp() == os.getpid():
            pytest.skip("pytest leads its own group; see the subprocess test")
        pid = os.getpid() if own == "pid" else os.getpgrp()
        state = _write_state(main_repo, pid=pid)
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)], runtime=_runtime(killed=killed)
        )

        assert code == 0
        assert killed == []
        assert not state.exists()

    @pytest.mark.parametrize("own", ["pid", "group"])
    def test_the_signalling_function_itself_refuses_this_scripts_own_process_or_group(
        self, monkeypatch, own
    ):
        if own == "group" and os.getpgrp() == os.getpid():
            pytest.skip("pytest leads its own group; see the subprocess test")
        calls: list[tuple[int, int]] = []
        monkeypatch.setattr(os, "killpg", lambda pid, sig: calls.append((pid, sig)))

        with pytest.raises(wps.ScriptError):
            wps.kill_process_group(os.getpid() if own == "pid" else os.getpgrp())

        assert calls == []

    def test_a_group_the_script_does_not_lead_is_still_its_own(self):
        # A child that inherits this group has a group id unlike its pid,
        # whoever launched pytest.
        probe = (
            "import os, sys; sys.path.insert(0, sys.argv[1]);"
            "import web_prototype_server as w;"
            "assert os.getpgrp() != os.getpid();"
            "print(w.is_own_process_or_group(os.getpgrp()))"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe, str(SCRIPTS_DIR)],
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "True"

    def test_start_records_the_start_time_beside_the_pid(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld()

        wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        state = json.loads(wps.paths(main_repo).state.read_text())
        assert (state["pid"], state["start_epoch"]) == (900, START_EPOCH)

    def test_start_stops_a_server_whose_start_time_cannot_be_read(
        self, main_repo, capsys
    ):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld()
        rt = dataclasses.replace(world.runtime(), start_time=lambda pid: None)

        code = wps.main(["start", "--repo", str(main_repo)], runtime=rt)

        captured = capsys.readouterr()
        assert code != 0
        assert "start time" in captured.err
        assert "http://" not in captured.out
        assert world.killed == [900]
        assert not wps.paths(main_repo).state.exists()


@posix_only
class TestProcessStartEpoch:
    def test_it_reads_when_the_process_started_not_when_it_was_asked(self):
        before = time.time()
        proc = subprocess.Popen(["sleep", "30"])
        after = time.time()
        try:
            time.sleep(4)  # a reading of "now" would land past the start window
            epoch = wps.process_start_epoch(proc.pid)
        finally:
            proc.kill()
            proc.wait()

        assert epoch is not None
        # `ps` reports whole seconds, and on Linux the start time drifts by up
        # to about two seconds from the clock; the sleep above is longer than
        # the allowance, so a reading of "now" still fails.
        assert before - 3 <= epoch <= after + 3

    def test_it_is_a_fresh_process_start_for_a_fresh_process(self):
        proc = subprocess.Popen(["sleep", "30"])
        try:
            epoch = wps.process_start_epoch(proc.pid)
        finally:
            proc.kill()
            proc.wait()

        assert epoch is not None
        assert abs(epoch - time.time()) < 10

    def test_it_is_none_for_a_pid_that_does_not_exist(self):
        proc = subprocess.Popen(["true"])
        proc.wait()

        assert wps.process_start_epoch(proc.pid) is None


# --- review fixes: identity, locking, cleanup, detection, answers -----------


@posix_only
class TestUnreadableStartTime:
    """When `ps` cannot read a live leader's start time, nothing is forgotten."""

    def test_find_keeps_the_state_and_says_it_cannot_tell(self, main_repo, capsys):
        state = _write_state(main_repo, pid=4242)

        code = wps.main(
            ["find", "--repo", str(main_repo)], runtime=_runtime(start_time=None)
        )

        assert code == wps.EXIT_FAILED
        assert state.exists()
        assert "4242" in capsys.readouterr().out

    def test_stop_fails_and_keeps_the_state_without_signalling(self, main_repo):
        state = _write_state(main_repo, pid=4242)
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)],
            runtime=_runtime(killed=killed, start_time=None),
        )

        assert code == wps.EXIT_FAILED
        assert killed == []
        assert state.exists()

    def test_start_refuses_to_spawn_a_second_server(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        state = _write_state(main_repo, pid=4242)
        world = FakeWorld()
        rt = dataclasses.replace(
            world.runtime(), leader_alive=lambda pid: True, start_time=lambda pid: None
        )

        code = wps.main(["start", "--repo", str(main_repo)], runtime=rt)

        assert code == wps.EXIT_FAILED
        assert world.spawned == []
        assert json.loads(state.read_text())["pid"] == 4242


@posix_only
class TestWorktreeLock:
    @pytest.mark.parametrize("command", ["start", "stop", "find"])
    def test_a_held_lock_fails_at_once_and_touches_nothing(
        self, main_repo, command, capsys
    ):
        fcntl = pytest.importorskip("fcntl")
        _configured(main_repo, "--cmd", "serve {port}")
        state = _write_state(main_repo, pid=4242)
        world = FakeWorld()
        where = wps.paths(main_repo)
        where.state_dir.mkdir(parents=True, exist_ok=True)
        with where.lock.open("a") as holder:
            fcntl.flock(holder, fcntl.LOCK_EX)
            code = wps.main(
                [command, "--repo", str(main_repo)], runtime=world.runtime()
            )

        assert code == wps.EXIT_FAILED
        assert world.spawned == []
        assert world.killed == []
        assert json.loads(state.read_text())["pid"] == 4242
        assert (
            "another start, stop, find, install, or remove" in capsys.readouterr().err
        )

    def test_a_start_that_fails_releases_the_lock(self, main_repo, capsys):
        _configured(main_repo, "--cmd", "serve {port}")
        _write_state(main_repo, pid=4242)
        failed = wps.main(
            ["start", "--repo", str(main_repo)], runtime=_runtime(answers=False)
        )
        capsys.readouterr()

        code = wps.main(["stop", "--repo", str(main_repo)], runtime=_runtime())

        assert failed == wps.EXIT_FAILED
        assert code == wps.EXIT_OK
        assert "stopped the dev server" in capsys.readouterr().out


@posix_only
class TestSpawnWithoutState:
    def test_an_interrupt_while_reading_the_start_time_stops_the_server(
        self, main_repo
    ):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld()

        def interrupted(pid):
            raise KeyboardInterrupt

        rt = dataclasses.replace(world.runtime(), start_time=interrupted)

        with pytest.raises(KeyboardInterrupt):
            wps.main(["start", "--repo", str(main_repo)], runtime=rt)

        assert world.killed == [900]
        assert not wps.paths(main_repo).state.exists()

    @pytest.mark.skipif(
        hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores modes"
    )
    def test_a_failed_state_write_stops_the_server(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld()
        state = wps.paths(main_repo).state

        def spawn_then_make_the_state_dir_read_only(command, cwd, log):
            proc = world._spawn(command, cwd, log)
            state.parent.chmod(0o500)  # the temp file for the atomic write fails
            return proc

        rt = dataclasses.replace(
            world.runtime(), spawn=spawn_then_make_the_state_dir_read_only
        )

        try:
            with pytest.raises(PermissionError):
                wps.main(["start", "--repo", str(main_repo)], runtime=rt)
        finally:
            state.parent.chmod(0o700)

        assert world.killed == [900]
        assert not state.exists()


@posix_only
class TestZombieLeader:
    @pytest.fixture(autouse=True)
    def _a_leader_that_is_not_our_child(self, monkeypatch):
        monkeypatch.setattr(os, "waitpid", lambda pid, flags: (0, 0))
        monkeypatch.setattr(os, "getpgid", lambda pid: pid)

    @pytest.mark.parametrize("stat", ["Z", "Z+", "Zs"])
    def test_a_zombie_leader_is_not_alive(self, stat):
        assert not wps.is_live_group_leader(
            4242, read_stat=lambda pid: stat, has_live_members=lambda pgid: False
        )

    def test_a_zombie_leader_whose_workers_still_run_is_alive(self):
        assert wps.is_live_group_leader(
            4242, read_stat=lambda pid: "Z", has_live_members=lambda pgid: True
        )

    @pytest.mark.parametrize("stat", ["Ss", "S+", None])
    def test_a_running_or_unreadable_leader_is_alive(self, stat):
        assert wps.is_live_group_leader(4242, read_stat=lambda pid: stat)


@posix_only
class TestProcessStat:
    def test_a_running_process_is_not_a_zombie(self):
        proc = subprocess.Popen(["sleep", "30"])
        try:
            stat = wps.process_stat(proc.pid)
            assert stat is not None
            assert not stat.startswith("Z")
        finally:
            proc.kill()
            proc.wait()

    def test_an_unreaped_dead_child_is_a_zombie(self):
        proc = subprocess.Popen(["true"])
        try:
            assert _wait_until(
                lambda: (wps.process_stat(proc.pid) or "").startswith("Z")
            )
        finally:
            proc.wait()

    def test_no_such_process_has_no_stat(self):
        assert wps.process_stat(_dead_pid()) is None


class TestPortReachesTheFramework:
    @pytest.mark.parametrize(
        "body",
        [
            "vite & node api.js",
            "vite | pino-pretty",
            "vite; echo done",
            'concurrently "vite" "tsc -w"',
            "run-p vite:serve api",
            "next dev && node after.js",
        ],
    )
    def test_a_body_that_runs_another_command_after_the_framework_asks(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.needs_command
        assert "more than one command" in found.reason

    @pytest.mark.parametrize("body", ["tsc && vite", "rimraf dist; next dev"])
    def test_a_command_before_the_framework_is_fine(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert not found.needs_command

    @pytest.mark.parametrize("body", ["vite 2>&1", "vite >&2", "next dev 1>&-"])
    def test_a_redirection_after_the_framework_is_not_another_command(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert not found.needs_command

    @pytest.mark.parametrize(
        "body", ["vite 2>&1 | tee out.log", "vite >&2 & node api.js"]
    )
    def test_a_redirection_does_not_hide_a_second_command(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert "more than one command" in found.reason

    @pytest.mark.parametrize(
        "body",
        [
            "react-scripts start & node server.js",
            "node server.js & react-scripts start",
            "react-scripts start | cat",
        ],
    )
    def test_an_environment_port_form_refuses_a_command_beside_the_framework(
        self, body
    ):
        found = wps.detect(FakeFiles({"package.json": _pkg(start=body)}))

        assert found.needs_command
        assert "more than one command" in found.reason

    def test_an_environment_port_form_allows_a_command_that_finishes_first(self):
        found = wps.detect(
            FakeFiles({"package.json": _pkg(start="tsc && react-scripts start")})
        )

        assert found.dev_command == "HOST=127.0.0.1 PORT={port} npm run start"


class TestNodeBindFailureDump:
    def test_a_node_dump_about_another_port_is_not_a_lost_race(self):
        log = (
            "Error: listen EADDRINUSE: address already in use :::24678\n"
            "    at Server.setupListenHandle\n"
            "  code: 'EADDRINUSE',\n"
            "  port: 24678\n"
        )

        assert not wps.log_shows_lost_port_race(log, 51234)

    def test_a_node_dump_about_the_chosen_port_is_a_lost_race(self):
        log = (
            "  code: 'EADDRINUSE',\n"
            "Error: listen EADDRINUSE: address already in use :::51234\n"
        )

        assert wps.log_shows_lost_port_race(log, 51234)

    def test_a_dump_naming_another_port_and_the_chosen_one_is_a_lost_race(self):
        log = (
            "Port 24678 is in use, trying another one...\n"
            "  code: 'EADDRINUSE',\n"
            "Error: listen EADDRINUSE: address already in use :::51234\n"
        )

        assert wps.log_shows_lost_port_race(log, 51234)


@posix_only
class TestHttpAnswers:
    @pytest.mark.parametrize("status", [200, 404, 500])
    def test_any_http_status_is_an_answer(self, status):
        port = _free_port()
        proc = subprocess.Popen(
            [sys.executable, str(SERVE), str(port), "--status", str(status)],
            start_new_session=True,
        )
        url = f"http://localhost:{port}"
        try:
            assert _wait_until(lambda: wps.http_answers(url))
        finally:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()

    def test_a_closed_port_is_no_answer(self):
        assert not wps.http_answers(f"http://localhost:{_free_port()}")


@posix_only
class TestDelayedAnswer:
    def test_the_url_is_reported_after_several_unanswered_polls(
        self, main_repo, capsys
    ):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld(answers_after=1.0)

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        assert code == 0
        assert capsys.readouterr().out.splitlines()[-1] == "http://localhost:41001"
        assert world.now >= 1.0
        assert len(world.polled) > 1


# --- PR #2599 review: framework position, loopback, ownership, locks, input ---


class TestFrameworkWordPosition:
    @pytest.mark.parametrize(
        "body",
        [
            "node vite.js",
            "node server.js --config vite.config.ts",
            "echo vite",
            "node ./scripts/vite",
            "vitest",
            "vite-node src/server.ts",
            "echo next dev",
            "node react-scripts start",
            "nodemon --exec ng serve",
        ],
    )
    def test_a_framework_name_that_is_only_an_argument_is_not_the_framework(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.needs_command
        assert "no known port form" in found.reason

    @pytest.mark.parametrize(
        "body",
        [
            "cross-env NODE_ENV=development vite",
            "NODE_ENV=development vite",
            "npx --no -- vite",
            "tsc && vite",
        ],
    )
    def test_the_framework_in_command_position_is_found(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.dev_command == (
            "npm run dev -- --port {port} --strictPort --host 127.0.0.1"
        )


def _every_built_in_command() -> list[str]:
    bodies = ["vite", "next dev", "ng serve", "react-scripts start"]
    markers = [name for names, _ in wps.MARKER_COMMANDS for name in names]
    commands = [wps.detect(FakeFiles({"package.json": _pkg(dev=b)})) for b in bodies]
    commands += [wps.detect(FakeFiles({m: ""})) for m in markers]
    return [found.dev_command for found in commands]


class TestEveryBuiltInCommandBindsLoopback:
    @pytest.mark.parametrize("command", _every_built_in_command())
    def test_the_command_names_the_loopback_host(self, command):
        assert command is not None
        assert wps.LOOPBACK_HOST in command

    def test_the_script_spells_the_loopback_address_only_in_its_constant(self):
        source = SCRIPT.read_text(encoding="utf-8")

        assert source.count('"127.0.0.1"') == 1
        assert 'LOOPBACK_HOST = "127.0.0.1"' in source


class TestScriptThatSetsItsOwnHost:
    @pytest.mark.parametrize(
        "body",
        [
            "vite --host 0.0.0.0",
            "HOST=0.0.0.0 react-scripts start",
            "next dev -H 0.0.0.0",
            "ng serve --host=0.0.0.0",
        ],
    )
    def test_a_body_that_sets_its_own_host_asks_for_a_command(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.needs_command
        assert "already sets a host" in found.reason


class _Proc:
    def __init__(self, pid=900, exits_at_poll=None):
        self.pid = pid
        self.polls = 0
        self.exits_at_poll = exits_at_poll

    def poll(self):
        self.polls += 1
        if self.exits_at_poll is not None and self.polls >= self.exits_at_poll:
            return 1
        return None

    def wait(self, timeout=None):
        return 1


def _wait(proc, groups, timeout_s=3):
    now = [0.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    rt = wps.Runtime(
        http_get=lambda url: True,
        clock=lambda: now[0],
        sleep=sleep,
        listener_groups=lambda port: groups,
    )
    outcome = wps._wait_for_answer(proc, "http://localhost:41001", 41001, timeout_s, rt)
    return outcome, sleeps


class TestAnswerOwnership:
    def test_an_answer_from_a_listener_in_the_spawned_group_counts_at_once(self):
        outcome, sleeps = _wait(_Proc(pid=900), groups={900})

        assert outcome is wps.WaitOutcome.ANSWERED
        assert wps.ANSWER_CONFIRM_S not in sleeps

    def test_an_answer_from_a_strangers_listener_never_counts(self):
        outcome, _ = _wait(_Proc(pid=900), groups={4242})

        assert outcome is wps.WaitOutcome.TIMED_OUT

    def test_a_server_that_loses_the_port_to_a_stranger_is_reported_as_exited(self):
        outcome, _ = _wait(_Proc(pid=900, exits_at_poll=3), groups={4242})

        assert outcome is wps.WaitOutcome.EXITED

    @pytest.mark.parametrize("groups", [None, set()])
    def test_without_listener_evidence_the_answer_needs_the_confirm_wait(self, groups):
        outcome, sleeps = _wait(_Proc(pid=900), groups=groups)

        assert outcome is wps.WaitOutcome.ANSWERED
        assert sleeps == [wps.ANSWER_CONFIRM_S]


@posix_only
class TestPortListenerGroups:
    @pytest.fixture(autouse=True)
    def _needs_a_working_lsof(self):
        if wps.port_listener_groups(_free_port()) is None:
            pytest.skip("lsof is missing or cannot list listeners on this host")

    def test_a_listener_in_this_process_is_in_this_process_group(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]

            groups = wps.port_listener_groups(port)

        assert groups == {os.getpgrp()}

    def test_a_port_nobody_listens_on_has_no_groups(self):
        assert wps.port_listener_groups(_free_port()) == set()


class TestConfigLock:
    def test_a_config_set_while_another_holds_the_lock_changes_nothing(
        self, main_repo, capsys
    ):
        fcntl = pytest.importorskip("fcntl")
        _configured(main_repo, "--cmd", "serve {port}")
        config = wps.paths(main_repo).config
        before = config.read_text()
        with (config.parent / "config.lock").open("a") as holder:
            fcntl.flock(holder, fcntl.LOCK_EX)
            code = wps.main(
                ["config", "set", "--repo", str(main_repo), "--timeout", "9"]
            )

        assert code == wps.EXIT_FAILED
        assert config.read_text() == before
        assert "another config set is running" in capsys.readouterr().err

    def test_config_set_releases_the_lock(self, main_repo):
        _configured(main_repo, "--cmd", "serve {port}")
        _configured(main_repo, "--timeout", "9")

        assert wps.load_config(wps.paths(main_repo)) == {
            "dev_command": "serve {port}",
            "start_timeout_s": 9,
        }


class TestInstallLockAndStatus:
    def test_an_install_while_another_holds_the_lock_runs_nothing(
        self, main_repo, capsys
    ):
        fcntl = pytest.importorskip("fcntl")
        _with_lockfile(main_repo)
        installer = FakeInstaller(main_repo, (0, ""))
        where = wps.paths(main_repo)
        where.state_dir.mkdir(parents=True, exist_ok=True)
        with where.lock.open("a") as holder:
            fcntl.flock(holder, fcntl.LOCK_EX)
            code = wps.main(
                ["install", "--repo", str(main_repo)], runtime=installer.runtime()
            )

        assert code == wps.EXIT_FAILED
        assert installer.commands == []
        assert not where.install_marker.exists()
        assert (
            "another start, stop, find, install, or remove" in capsys.readouterr().err
        )

    @pytest.mark.parametrize(
        ("results", "expected"),
        [([], "not run"), ([(1, "boom")], "incomplete"), ([(0, "")], "complete")],
    )
    def test_install_status_reports_the_marker(
        self, main_repo, capsys, results, expected
    ):
        _with_lockfile(main_repo)
        installer = FakeInstaller(main_repo, *results)
        if results:
            wps.main(["install", "--repo", str(main_repo)], runtime=installer.runtime())
        capsys.readouterr()

        code = wps.main(["install", "--status", "--repo", str(main_repo)])

        assert code == wps.EXIT_OK
        assert capsys.readouterr().out.strip() == expected

    def test_install_status_runs_no_install(self, main_repo):
        _with_lockfile(main_repo)
        installer = FakeInstaller(main_repo)

        wps.main(
            ["install", "--status", "--repo", str(main_repo)],
            runtime=installer.runtime(),
        )

        assert installer.commands == []


class TestHandEditedInput:
    @pytest.mark.parametrize("text", ["[1, 2]", '"serve"', "null"])
    def test_a_config_that_is_not_an_object_is_reported(self, main_repo, capsys, text):
        config = wps.paths(main_repo).config
        config.parent.mkdir(parents=True)
        config.write_text(text)

        code = wps.main(
            ["start", "--repo", str(main_repo)], runtime=FakeWorld().runtime()
        )

        assert code == wps.EXIT_FAILED
        assert "must hold a JSON object" in capsys.readouterr().err

    @pytest.mark.parametrize("command", [42, ["serve", "{port}"], None, True])
    def test_a_config_command_that_is_not_text_is_refused(
        self, main_repo, capsys, command
    ):
        config = wps.paths(main_repo).config
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"dev_command": command}))
        world = FakeWorld()

        code = wps.main(["start", "--repo", str(main_repo)], runtime=world.runtime())

        if command is None:  # an explicit null means "no saved command"
            assert code == wps.EXIT_NEEDS_COMMAND
        else:
            assert code == wps.EXIT_FAILED
            assert "dev_command in the config" in capsys.readouterr().err
        assert world.spawned == []

    @pytest.mark.parametrize(
        "change",
        [
            {"pid": "777"},
            {"pid": 0},
            {"pid": 1},
            {"pid": True},
            {"url": None},
            {"url": 41500},
            {"pid": 2**31},
            {"url": "http://127.0.0.1:65536"},
        ],
    )
    def test_a_state_file_no_server_could_have_written_is_discarded_unsignalled(
        self, main_repo, change
    ):
        # Everything else is valid and the runtime calls the pid ours, so only
        # the field under test can keep the pid from being signalled.
        state = _write_state(main_repo, **change)
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)], runtime=_runtime(killed=killed)
        )

        assert code == wps.EXIT_OK
        assert killed == []
        assert not state.exists()

    @pytest.mark.parametrize(
        "change",
        [{"pid": 2}, {"pid": 2**31 - 1}, {"url": "http://127.0.0.1:65535"}],
        ids=["lowest-pid", "highest-pid", "highest-port"],
    )
    def test_a_state_file_at_the_bounds_is_trusted(self, main_repo, change):
        state = _write_state(main_repo, **change)
        recorded_pid = json.loads(state.read_text())["pid"]
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)], runtime=_runtime(killed=killed)
        )

        assert code == wps.EXIT_OK
        assert killed == [recorded_pid]

    def test_a_state_file_that_is_not_an_object_is_discarded(self, main_repo):
        where = wps.paths(main_repo)
        where.state_dir.mkdir(parents=True)
        where.state.write_text("[777]")
        killed: list[int] = []

        code = wps.main(
            ["stop", "--repo", str(main_repo)], runtime=_runtime(killed=killed)
        )

        assert code == wps.EXIT_OK
        assert killed == []
        assert not where.state.exists()

    @pytest.mark.parametrize(
        "package_json",
        [
            '{"scripts": ["vite"]}',
            '{"scripts": {"dev": 42}}',
            '{"scripts": {"dev": ""}}',
            "[]",
            '"vite"',
        ],
    )
    def test_a_package_json_without_usable_scripts_falls_back_to_markers(
        self, package_json
    ):
        found = wps.detect(
            FakeFiles({"package.json": package_json, "vite.config.ts": ""})
        )

        assert found.script is None
        assert found.dev_command == (
            "npx --no -- vite --port {port} --strictPort --host 127.0.0.1"
        )

    def test_an_install_marker_with_unknown_text_reads_as_not_run(
        self, main_repo, capsys
    ):
        where = wps.paths(main_repo)
        where.state_dir.mkdir(parents=True)
        where.install_marker.write_text("done-ish\n")

        wps.main(["install", "--status", "--repo", str(main_repo)])

        assert capsys.readouterr().out.strip() == "not run"


# --- adversarial run on the PR #2599 fixes: each reproduced finding ----------


class TestFindChecksWhoAnswers:
    def test_a_stranger_answering_on_the_recorded_port_is_not_our_server(
        self, main_repo, capsys
    ):
        _write_state(main_repo, pid=777, listener_in_group=True)

        code = wps.main(
            ["find", "--repo", str(main_repo)], runtime=_runtime(groups={4242})
        )

        assert code != 0
        assert "another process answers on port 41500" in capsys.readouterr().out
        assert wps.paths(main_repo).state.exists()  # only stop may signal it

    def test_start_refuses_while_a_stranger_answers_for_a_live_server(
        self, main_repo, capsys
    ):
        _configured(main_repo, "--cmd", "serve {port}")
        _write_state(main_repo, pid=777, listener_in_group=True)

        code = wps.main(
            ["start", "--repo", str(main_repo)], runtime=_runtime(groups={4242})
        )

        assert code == wps.EXIT_FAILED
        assert "run stop first" in capsys.readouterr().err

    def test_a_server_whose_listener_was_never_in_its_group_is_still_ours(
        self, main_repo, capsys
    ):
        _write_state(main_repo, pid=777, listener_in_group=False)  # docker -p

        code = wps.main(
            ["find", "--repo", str(main_repo)], runtime=_runtime(groups={4242})
        )

        assert code == wps.EXIT_OK
        assert capsys.readouterr().out.strip() == "http://localhost:41500"

    @pytest.mark.parametrize(("groups", "owned"), [({900}, True), ({4242}, False)])
    def test_start_records_whether_the_group_held_the_port(
        self, main_repo, groups, owned
    ):
        _configured(main_repo, "--cmd", "serve {port}")
        world = FakeWorld()
        rt = dataclasses.replace(world.runtime(), listener_groups=lambda p: groups)

        code = wps.main(["start", "--repo", str(main_repo)], runtime=rt)

        assert code == wps.EXIT_OK
        state = json.loads(wps.paths(main_repo).state.read_text())
        assert state["listener_in_group"] is owned

    def test_a_listener_in_the_recorded_group_is_our_server(self, main_repo, capsys):
        _write_state(main_repo, pid=777)

        code = wps.main(
            ["find", "--repo", str(main_repo)], runtime=_runtime(groups={777})
        )

        assert code == wps.EXIT_OK
        assert capsys.readouterr().out.strip() == "http://localhost:41500"


class TestReportedUrlHost:
    def test_a_command_bound_to_loopback_is_reported_on_the_loopback_address(
        self, main_repo, capsys
    ):
        _configured(main_repo, "--cmd", "serve {port} --host 127.0.0.1")

        code = wps.main(
            ["start", "--repo", str(main_repo)], runtime=FakeWorld().runtime()
        )

        assert code == wps.EXIT_OK
        assert capsys.readouterr().out.splitlines()[-1] == "http://127.0.0.1:41001"

    def test_a_command_that_names_no_address_is_reported_on_localhost(
        self, main_repo, capsys
    ):
        _configured(main_repo, "--cmd", "serve {port}")

        wps.main(["start", "--repo", str(main_repo)], runtime=FakeWorld().runtime())

        assert capsys.readouterr().out.splitlines()[-1] == "http://localhost:41001"


class TestBodiesThatSwallowAppendedArguments:
    @pytest.mark.parametrize(
        "body", ["vite #comment", "vite # note", "vite\nnode api.js"]
    )
    def test_a_comment_or_newline_after_the_framework_asks_for_a_command(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.needs_command

    @pytest.mark.parametrize("body", ["vite\r", "vite \\", "vite\t--open"])
    def test_a_control_character_or_trailing_backslash_asks_for_a_command(self, body):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.needs_command
        assert "control character or a trailing backslash" in found.reason

    def test_a_hash_inside_a_word_is_not_a_comment(self):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev="vite --mode a#b")}))

        assert not found.needs_command


class TestQuotedOrLongFormAddressFlags:
    @pytest.mark.parametrize(
        ("body", "reason"),
        [
            ("vite '--host' 0.0.0.0", "already sets a host"),
            ('vite "--port" 4000', "already sets a port"),
            ("next dev --hostname 0.0.0.0", "already sets a host"),
        ],
    )
    def test_a_quoted_or_long_form_flag_is_still_seen(self, body, reason):
        found = wps.detect(FakeFiles({"package.json": _pkg(dev=body)}))

        assert found.needs_command
        assert reason in found.reason


class TestInstallMarkerFollowsTheLockfile:
    def test_a_lockfile_added_after_a_no_op_install_reads_incomplete(self, main_repo):
        installer = FakeInstaller(main_repo)
        wps.main(["install", "--repo", str(main_repo)], runtime=installer.runtime())
        where = wps.paths(main_repo)
        assert wps.install_state(where, main_repo) is wps.InstallState.COMPLETE

        _with_lockfile(main_repo)

        assert wps.install_state(where, main_repo) is wps.InstallState.INCOMPLETE

    def test_a_changed_lockfile_reads_incomplete_until_installed_again(self, main_repo):
        _with_lockfile(main_repo)
        installer = FakeInstaller(main_repo, (0, ""), (0, ""))
        wps.main(["install", "--repo", str(main_repo)], runtime=installer.runtime())
        where = wps.paths(main_repo)

        (main_repo / "package-lock.json").write_text('{"changed": true}\n')
        stale = wps.install_state(where, main_repo)
        wps.main(["install", "--repo", str(main_repo)], runtime=installer.runtime())

        assert stale is wps.InstallState.INCOMPLETE
        assert wps.install_state(where, main_repo) is wps.InstallState.COMPLETE


class TestHostileProjectFiles:
    def test_a_deeply_nested_package_json_falls_back_to_markers(self, tmp_path):
        (tmp_path / "package.json").write_text("[" * 100_000)
        (tmp_path / "vite.config.ts").write_text("")

        found = wps.detect(wps.DiskFiles(tmp_path))

        assert found.script is None
        assert found.dev_command is not None

    @posix_only
    def test_a_package_json_that_is_a_device_is_not_read(self, tmp_path):
        (tmp_path / "package.json").symlink_to("/dev/zero")

        assert wps.DiskFiles(tmp_path).read_text("package.json") is None

    def test_an_oversized_package_json_is_not_read(self, tmp_path):
        (tmp_path / "package.json").write_text('{"scripts": {"dev": "vite"}}')

        assert wps.DiskFiles(tmp_path, max_bytes=10).read_text("package.json") is None
        assert wps.DiskFiles(tmp_path, max_bytes=100).read_text("package.json")


class TestStateUrl:
    @pytest.mark.parametrize(
        "url", ["file:///etc/hosts", "http://evil.example:80", "https://localhost:1"]
    )
    def test_a_recorded_url_start_never_writes_is_not_reported(
        self, main_repo, capsys, url
    ):
        _write_state(main_repo, url=url)

        code = wps.main(["find", "--repo", str(main_repo)], runtime=_runtime())

        assert code != 0
        assert url not in capsys.readouterr().out
        assert not wps.paths(main_repo).state.exists()


class TestForeignListener:
    def test_a_long_lived_server_behind_a_foreign_listener_is_accepted(self):
        outcome, _ = _wait(_Proc(pid=900), groups={4242}, timeout_s=30)

        assert outcome is wps.WaitOutcome.ANSWERED

    def test_a_foreign_listener_is_not_accepted_before_the_confirm_window(self):
        outcome, _ = _wait(
            _Proc(pid=900),
            groups={4242},
            timeout_s=wps.FOREIGN_LISTENER_CONFIRM_S - 1,
        )

        assert outcome is wps.WaitOutcome.TIMED_OUT


class TestLoopbackBindDetection:
    @pytest.mark.parametrize(
        ("command", "host"),
        [
            ("vite --port {port} --host 127.0.0.1", "127.0.0.1"),
            ("next dev -p {port} -H 127.0.0.1", "127.0.0.1"),
            ("HOST=127.0.0.1 PORT={port} npm start", "127.0.0.1"),
            ("VITE_API=http://127.0.0.1:8000 vite --port {port}", "localhost"),
            ("serve {port} --upstream 127.0.0.1", "localhost"),
            ("serve {port} --host 127.0.0.10", "localhost"),
        ],
    )
    def test_the_url_host_follows_the_bind_flag_not_any_mention(self, command, host):
        assert wps._url_host(command) == host
