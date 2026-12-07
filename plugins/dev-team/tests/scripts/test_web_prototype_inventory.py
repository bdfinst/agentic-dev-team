"""Unit tests for scripts/web_prototype_inventory.py (epic #2555, slice 6).

Behavioural: a git repository with a prototype branch goes in; the inventory's
JSON, exit code, and stderr come out. Framework fixture apps live in
tests/scripts/fixtures/web_prototype_inventory/<name>/ and are committed onto
a `proto/x` branch of a throwaway repository.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS = _REPO_ROOT / "plugins" / "dev-team" / "scripts"
sys.path.insert(0, str(_SCRIPTS))
sys.path.insert(0, str(_SCRIPTS / "lib"))

# importlib import mode does not put this directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from git_fixtures import git, init, isolate_git

SCRIPT = _SCRIPTS / "web_prototype_inventory.py"
FIXTURES = Path(__file__).parent / "fixtures" / "web_prototype_inventory"


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch, tmp_path):
    isolate_git(monkeypatch, [tmp_path])


def make_repo(root: Path, files: dict[str, str], *, default: str = "main") -> Path:
    """A repository whose `default` branch holds a README and whose `proto/x`
    branch adds `files` on top of it."""
    repo = root / "repo"
    repo.mkdir()
    init(repo, default)
    (repo / "README.md").write_text("base\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "switch", "-q", "-c", "proto/x")
    for name, text in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    if files:
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "prototype")
    return repo


def run_inventory(repo: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--repo", str(repo), *extra],
        capture_output=True,
        text=True,
        check=False,
    )


def inventory(repo: Path, *extra: str) -> dict:
    result = run_inventory(repo, *extra)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class TestUnknownStack:
    def test_lists_every_changed_file_as_unclassified(self, tmp_path):
        repo = make_repo(
            tmp_path,
            {"app/main.py": "print(1)\nprint(2)\n", "docs/notes.txt": "hello\n"},
        )

        report = inventory(repo)

        assert report["files_changed"] == 2
        assert report["loc_added"] == 3
        assert report["loc_deleted"] == 0
        assert report["loc_delta"] == 3
        assert report["unclassified"] == ["app/main.py", "docs/notes.txt"]
        assert report["stack"] == []

    def test_loc_delta_is_added_minus_deleted(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "1\n2\n3\n"})
        (repo / "a.txt").write_text("1\n")
        git(repo, "commit", "-q", "-am", "shrink")

        report = inventory(repo)

        assert (report["loc_added"], report["loc_deleted"]) == (1, 0)
        assert report["loc_delta"] == 1

    def test_binary_file_counts_as_a_changed_file_with_no_lines(self, tmp_path):
        repo = make_repo(tmp_path, {})
        (repo / "logo.png").write_bytes(b"\x89PNG\x00\x00\xff\xfe")
        git(repo, "add", "logo.png")
        git(repo, "commit", "-q", "-m", "logo")

        report = inventory(repo)

        assert report["files_changed"] == 1
        assert report["loc_delta"] == 0
        assert report["unclassified"] == ["logo.png"]


class TestEmptyDiff:
    def test_no_changes_gives_zero_counts_and_empty_lists(self, tmp_path):
        repo = make_repo(tmp_path, {})

        report = inventory(repo)

        assert report["files_changed"] == 0
        assert report["loc_delta"] == 0
        assert report["unclassified"] == []
        assert report["stack"] == []

    def test_default_branch_falls_back_to_master(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"}, default="master")

        report = inventory(repo)

        assert report["base"] == "master"
        assert report["files_changed"] == 1


class TestGitFailure:
    def test_missing_base_ref_exits_2_with_git_error_and_no_json(self, tmp_path):
        repo = make_repo(tmp_path, {"a.txt": "x\n"})

        result = run_inventory(repo, "--base", "no-such-ref")

        assert result.returncode == 2
        assert result.stdout == ""
        assert "no-such-ref" in result.stderr or "unknown revision" in result.stderr

    def test_no_default_branch_exits_2(self, tmp_path):
        repo = make_repo(tmp_path, {}, default="trunk")

        result = run_inventory(repo)

        assert result.returncode == 2
        assert result.stdout == ""
        assert "main" in result.stderr
