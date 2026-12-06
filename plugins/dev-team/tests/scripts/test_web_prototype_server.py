"""Tests for scripts/web_prototype_server.py (the /web-prototype dev-server script).

Detection runs over an in-memory file set. Anything that starts a process uses a
stdlib `http.server` fixture command, runs the script as a real subprocess so no
child is left as a zombie of the test run, and stops what it started.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parent.parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
# importlib import mode does not put this directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import web_prototype_server as wps
from git_fixtures import commit as _commit
from git_fixtures import git as _git
from git_fixtures import init as _init
from git_fixtures import isolate_git

FIXTURES = Path(__file__).parent / "fixtures" / "web_prototype"


@pytest.fixture(autouse=True)
def _hermetic_git(monkeypatch, tmp_path):
    """Keep git away from the host config, an inherited GIT_DIR, and any
    repository above the temporary directory."""
    isolate_git(monkeypatch, [tmp_path.parent])


@pytest.fixture
def main_repo(tmp_path: Path) -> Path:
    root = tmp_path / "main"
    root.mkdir()
    _init(root)
    _commit(root, "seed.txt", "chore: seed")
    return root


def _worktree(main: Path, name: str) -> Path:
    path = main.parent / name
    _git(main, "worktree", "add", "-q", "-b", f"proto/{name}", str(path))
    return path


@pytest.fixture
def worktrees(main_repo: Path) -> tuple[Path, Path]:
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
                "npm run dev:prototype -- --port {port} --strictPort",
            ),
            ("dev", "next dev", "npm run dev -- -p {port}"),
            ("start", "ng serve", "npm run start -- --port {port}"),
            ("start", "react-scripts start", "PORT={port} npm run start"),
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

    def test_an_unknown_script_is_not_replaced_by_a_marker_guess(self):
        files = FakeFiles(
            {"package.json": _pkg(dev="node server.js"), "vite.config.ts": ""}
        )

        assert wps.detect(files).needs_command

    def test_malformed_package_json_falls_back_to_markers(self):
        files = FakeFiles({"package.json": "{not json", "vite.config.ts": ""})

        assert wps.detect(files).dev_command == "npx vite --port {port} --strictPort"


class TestDevCommandByMarker:
    @pytest.mark.parametrize(
        ("marker", "expected"),
        [
            ("vite.config.ts", "npx vite --port {port} --strictPort"),
            ("svelte.config.js", "npx vite dev --port {port} --strictPort"),
            ("next.config.mjs", "npx next dev -p {port}"),
            ("angular.json", "npx ng serve --port {port}"),
        ],
    )
    def test_a_framework_marker_picks_its_command(self, marker, expected):
        found = wps.detect(FakeFiles({marker: ""}))

        assert found.dev_command == expected
        assert found.script is None

    def test_markers_inside_node_modules_are_not_considered(self):
        found = wps.detect(FakeFiles({"node_modules/vite/vite.config.ts": ""}))

        assert found.needs_command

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


class TestDetectOnDisk:
    def test_detect_cli_reports_json_for_a_project_directory(self, capsys):
        project = FIXTURES / "vite_project"

        code = wps.main(["detect", "--repo", str(project)])

        report = json.loads(capsys.readouterr().out)
        assert code == 0
        assert report["dev_command"] == "npm run dev -- --port {port} --strictPort"
        assert report["install_command"] == "npm ci"
        assert report["needs_command"] is False


class TestWindows:
    def test_windows_exits_non_zero_and_starts_nothing(self, capsys):
        code = wps.main(["detect"], platform="win32")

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

    def test_the_script_leaves_every_checkout_clean(self, main_repo, worktrees):
        one, two = worktrees
        wps.main(
            [
                "config",
                "set",
                "--repo",
                str(one),
                "--cmd",
                "serve {port}",
                "--timeout",
                "9",
            ]
        )
        for repo in (one, two):
            paths = wps.paths(repo)
            paths.state_dir.mkdir(parents=True, exist_ok=True)
            paths.log.write_text("log\n")

        for checkout in (main_repo, one, two):
            assert _git(checkout, "status", "--porcelain") == ""

    def test_outside_a_git_repository_is_a_clear_error(self, tmp_path, capsys):
        plain = tmp_path / "plain"
        plain.mkdir()

        code = wps.main(
            ["config", "set", "--repo", str(plain), "--cmd", "serve {port}"]
        )

        assert code != 0
        assert "not a git repository" in capsys.readouterr().err
