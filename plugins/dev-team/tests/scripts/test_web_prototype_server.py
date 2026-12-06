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

import web_prototype_server as wps

FIXTURES = Path(__file__).parent / "fixtures" / "web_prototype"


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
