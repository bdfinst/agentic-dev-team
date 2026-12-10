"""Tests for scripts/fetch_impact_map.py with a fake `gh` on PATH.

The fake answers `gh run list` with a run id and `gh run download` by writing
the payload in FAKE_GH_MAP to the --dir it was given.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "fetch_impact_map.py"
FAKE_GH = """#!/bin/sh
echo "$*" >> "$FAKE_GH_LOG"
[ -n "$FAKE_GH_FAIL" ] && { echo "$FAKE_GH_FAIL" >&2; exit 1; }
case "$1 $2" in
  "run list") echo "${FAKE_GH_RUN_ID-42}" ;;
  "run download")
    while [ $# -gt 0 ]; do [ "$1" = --dir ] && dir="$2"; shift; done
    printf '%s' "$FAKE_GH_MAP" > "$dir/impact-map.json" ;;
esac
"""
VALID_MAP = json.dumps(
    {"version": 1, "files": {"scripts/a.py": ["tests/test_a.py::t"]}}
)


def _run(tmp_path, **env_extra):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    env = {
        "PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin",
        "XDG_CACHE_HOME": str(tmp_path / "xdg"),
        "FAKE_GH_LOG": str(tmp_path / "gh.log"),
        **env_extra,
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _stored(tmp_path):
    return tmp_path / "xdg" / "agentic-dev-team" / "impact-map.json"


def test_a_valid_artifact_is_stored_in_the_shared_cache(tmp_path):
    result = _run(tmp_path, FAKE_GH_MAP=VALID_MAP)
    assert result.returncode == 0, result.stderr
    assert json.loads(_stored(tmp_path).read_text())["files"] == {
        "scripts/a.py": ["tests/test_a.py::t"]
    }
    list_call, download_call = (tmp_path / "gh.log").read_text().splitlines()
    assert "--workflow impact-map.yml --branch main --status success" in list_call
    assert download_call.startswith("run download 42 --name impact-map ")


def test_a_gh_failure_is_reported_without_replacing_the_stored_map(tmp_path):
    _stored(tmp_path).parent.mkdir(parents=True)
    _stored(tmp_path).write_text(VALID_MAP)
    result = _run(tmp_path, FAKE_GH_FAIL="HTTP 401: Bad credentials")
    assert result.returncode == 1
    assert "HTTP 401: Bad credentials" in result.stderr
    assert _stored(tmp_path).read_text() == VALID_MAP


def test_an_invalid_artifact_is_not_stored(tmp_path):
    result = _run(tmp_path, FAKE_GH_MAP="not json")
    assert result.returncode == 1
    assert "no valid impact-map.json" in result.stderr
    assert not _stored(tmp_path).exists()


def test_no_successful_run_is_reported(tmp_path):
    result = _run(tmp_path, FAKE_GH_RUN_ID="", FAKE_GH_MAP=VALID_MAP)
    assert result.returncode == 1
    assert "no successful impact-map.yml run" in result.stderr
