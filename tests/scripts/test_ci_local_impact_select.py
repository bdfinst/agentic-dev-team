"""Tests for scripts/ci-local.sh --impact-select, the pre-push pytest narrowing.

Each test builds a throwaway git repo holding a copy of ci-local.sh and the
scripts it calls, one mapped source file, and two test files: one the map
selects and one it does not. The unselected file always fails, so a green
narrowed run proves the narrowing happened, and a red one proves a full run.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPTS = ("ci-local.sh", "lib/ci-timing.sh", "impact_tests.py", "ci_tree_cache.py")
PYTEST_DIRS = (
    "plugins/dev-team/tests",
    "tests/repo",
    "tests/agents",
    "tests/commands",
    "tests/docs",
    "tests/knowledge",
    "tests/stack_aware",
    "tests/skills",
    "tests/scripts",
    "tests/hooks",
)
SELECTED = "tests/scripts/test_selected.py"
UNSELECTED_FAILING = "tests/scripts/test_unselected.py"
EXCLUDED = "tests/scripts/test_csharp_stryker_net_wrapper.py"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    for rel in SCRIPTS:
        dest = root / "scripts" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / "scripts" / rel, dest)
    for rel in PYTEST_DIRS:
        (root / rel).mkdir(parents=True, exist_ok=True)
    (root / "scripts/widget.py").write_text("VALUE = 1\n")
    (root / "scripts/unmapped.py").write_text("VALUE = 1\n")
    (root / SELECTED).write_text("def test_selected():\n    assert True\n")
    (root / UNSELECTED_FAILING).write_text("def test_unselected():\n    assert False\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    return root


def _write_map(path: Path, repo: Path, files: dict, *, commit: bool = True) -> Path:
    payload = {"version": 1, "files": files}
    if commit:
        payload["commit"] = _git(repo, "rev-parse", "HEAD")
    path.write_text(json.dumps(payload))
    return path


@pytest.fixture
def impact_map(tmp_path, repo):
    """A map built at the repo's base commit."""
    return _write_map(
        tmp_path / "impact-map.json",
        repo,
        {"scripts/widget.py": [f"{SELECTED}::test_selected"]},
    )


def _commit(repo: Path, rel: str) -> tuple[str, str]:
    base = _git(repo, "rev-parse", "HEAD")
    with (repo / rel).open("a") as handle:
        handle.write("# changed\n")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", rel)
    return base, _git(repo, "rev-parse", "HEAD")


def _run(repo: Path, tmp_path: Path, base: str, head: str, **env_extra: str):
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_path / "home"),
        "XDG_CACHE_HOME": str(tmp_path / "xdg"),
        "LANG": "C",
        "LC_ALL": "C",
        # One xdist worker: the suite here is two files, and worker startup
        # per core dominated the run time.
        "PYTEST_XDIST_AUTO_NUM_WORKERS": "1",
        **env_extra,
    }
    return subprocess.run(
        [
            "bash",
            "scripts/ci-local.sh",
            "--only=chk_hook_units",
            "--impact-select",
            base,
            head,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _tree_cache_is_fresh(repo: Path, tmp_path: Path) -> bool:
    env = {**os.environ, "XDG_CACHE_HOME": str(tmp_path / "xdg")}
    return (
        subprocess.run(
            ["python3", "scripts/ci_tree_cache.py", "is-fresh", "chk_hook_units"],
            cwd=repo,
            env=env,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


def test_a_mapped_change_runs_only_its_selected_tests(repo, impact_map, tmp_path):
    base, head = _commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert "pytest: impact-selected 1 test file(s)" in result.stdout
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_failing_selected_test_fails_the_gate(repo, tmp_path):
    (repo / SELECTED).write_text("def test_selected():\n    assert False\n")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "red")
    # Built after the red commit, so the edited test predates the map.
    map_path = _write_map(
        tmp_path / "red-map.json",
        repo,
        {"scripts/widget.py": [f"{SELECTED}::test_selected"]},
    )
    base, head = _commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(map_path))
    assert "pytest: impact-selected 1 test file(s)" in result.stdout
    assert result.returncode == 1


def test_only_a_full_green_run_records_the_tree_cache(repo, impact_map, tmp_path):
    base, head = _commit(repo, "scripts/widget.py")
    narrowed = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert "pytest: impact-selected 1 test file(s)" in narrowed.stdout
    assert narrowed.returncode == 0, narrowed.stdout + narrowed.stderr
    assert not _tree_cache_is_fresh(repo, tmp_path)

    _git(repo, "rm", "-q", UNSELECTED_FAILING)
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "rm")
    full = _run(repo, tmp_path, base, head, CI_LOCAL_FULL="1")
    assert full.returncode == 0, full.stdout + full.stderr
    assert _tree_cache_is_fresh(repo, tmp_path)


def test_an_uncommitted_unmapped_edit_runs_the_full_list(repo, impact_map, tmp_path):
    base, head = _commit(repo, "scripts/widget.py")
    with (repo / "scripts/unmapped.py").open("a") as handle:
        handle.write("# uncommitted\n")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert "scripts/unmapped.py is absent from the impact map" in result.stdout
    assert result.returncode == 1


def test_a_missing_push_range_runs_the_full_list(repo, impact_map, tmp_path):
    result = _run(repo, tmp_path, "", "", CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert "pytest: full suite — no push range supplied" in result.stdout
    assert result.returncode == 1


@pytest.mark.parametrize(
    ("selected_tests", "expected"),
    [
        (
            [EXCLUDED],
            "pytest: full suite — the selection holds only excluded test files",
        ),
        ([SELECTED, EXCLUDED], "pytest: impact-selected 1 test file(s)"),
    ],
    ids=["only-excluded", "mixed"],
)
def test_excluded_test_files_never_count_as_a_selection(
    repo, tmp_path, selected_tests, expected
):
    map_path = _write_map(
        tmp_path / "excluded-map.json",
        repo,
        {"scripts/widget.py": [f"{t}::test_x" for t in selected_tests]},
    )
    base, head = _commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(map_path))
    assert expected in result.stdout


@pytest.mark.parametrize(
    ("changed", "env_extra", "reason"),
    [
        ("scripts/widget.py", {"CI_LOCAL_FULL": "1"}, "CI_LOCAL_FULL=1"),
        (
            "scripts/unmapped.py",
            {},
            "scripts/unmapped.py is absent from the impact map",
        ),
        (SELECTED, {}, f"{SELECTED} is a test file"),
        ("scripts/widget.py", {"CI_LOCAL_IMPACT_MAP": "/nonexistent"}, "no impact map"),
    ],
    ids=["opt-out", "unmapped-file", "changed-test-file", "no-map"],
)
def test_an_unprovable_selection_runs_the_full_list_and_names_why(
    repo, impact_map, tmp_path, changed, env_extra, reason
):
    base, head = _commit(repo, changed)
    env = {"CI_LOCAL_IMPACT_MAP": str(impact_map), **env_extra}
    result = _run(repo, tmp_path, base, head, **env)
    assert "pytest: full suite — " in result.stdout
    assert reason in result.stdout
    # The full list reaches the unselected, always-failing test.
    assert result.returncode == 1


def test_a_test_added_since_the_map_was_built_runs_the_full_list(
    repo, impact_map, tmp_path
):
    """An earlier push added a test; this push changes only a mapped file."""
    (repo / "tests/scripts/test_new.py").write_text("def test_new():\n    pass\n")
    _git(repo, "add", "tests/scripts/test_new.py")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "new")
    base, head = _commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert "tests/scripts/test_new.py is a test file" in result.stdout
    assert result.returncode == 1


def test_a_map_without_a_build_commit_runs_the_full_list(repo, tmp_path):
    map_path = _write_map(
        tmp_path / "old-map.json",
        repo,
        {"scripts/widget.py": [f"{SELECTED}::test_selected"]},
        commit=False,
    )
    base, head = _commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(map_path))
    assert "the map records no build commit" in result.stdout
    assert result.returncode == 1


def test_a_selected_test_that_no_longer_exists_runs_the_full_list(repo, tmp_path):
    map_path = _write_map(
        tmp_path / "gone-map.json",
        repo,
        {"scripts/widget.py": ["tests/scripts/test_gone.py::test_x"]},
    )
    base, head = _commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(map_path))
    assert "selected test tests/scripts/test_gone.py no longer exists" in result.stdout
    assert result.returncode == 1
