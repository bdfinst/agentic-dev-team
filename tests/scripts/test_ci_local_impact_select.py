"""Tests for scripts/ci-local.sh --impact-select, the pre-push pytest narrowing.

Each test builds a throwaway git repo holding a copy of ci-local.sh and the
scripts it calls, one mapped source file, and two test files: one the map
selects and one it does not. The unselected file always fails, so a green
narrowed run proves the narrowing happened, and a red one proves a full run.

The refusal rules themselves live in scripts/impact_tests.py and are tested in
test_impact_tests.py. These tests cover what the shell owns: the opt-outs, the
mode line, passing the push range and exclusions through, and the tree cache.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPTS = (
    "ci-local.sh",
    "lib/ci-timing.sh",
    "impact_tests.py",
    "ci_tree_cache.py",
    "pytest_shard.py",
)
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
EXCLUDED = (
    "tests/scripts/test_csharp_stryker_net_wrapper.py",
    "tests/scripts/test_csharp_stryker_net_status_loop.py",
)
NARROWED_TO_ONE = "pytest: impact-selected 1 test file(s)"
FULL_SUITE = "pytest: full suite — "
# Pinned so a contributor's global git config (signing, hooks) cannot make a
# fixture commit fail or prompt.
GIT_CONFIG = (
    "-c", "user.email=t@t", "-c", "user.name=t",
    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
)  # fmt: skip


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *GIT_CONFIG, *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


def _append_and_commit(repo: Path, rel: str) -> tuple[str, str]:
    base = _git(repo, "rev-parse", "HEAD")
    with (repo / rel).open("a") as handle:
        handle.write("# changed\n")
    return base, _commit_all(repo, rel)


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
    (root / SELECTED).write_text("def test_selected():\n    assert True\n")
    (root / UNSELECTED_FAILING).write_text("def test_unselected():\n    assert False\n")
    _git(root, "init", "-q", "-b", "main")
    _commit_all(root, "base")
    return root


def _write_map(path: Path, repo: Path, tests: list[str]) -> Path:
    path.write_text(
        json.dumps(
            {
                "version": 2,
                "commit": _git(repo, "rev-parse", "HEAD"),
                "files": {"scripts/widget.py": [f"{t}::test_x" for t in tests]},
            }
        )
    )
    return path


@pytest.fixture
def impact_map(tmp_path, repo):
    """A map built at the repo's base commit."""
    return _write_map(tmp_path / "impact-map.json", repo, [SELECTED])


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
    command = ["bash", "scripts/ci-local.sh", "--only=chk_hook_units"]
    command += ["--impact-select", base, head]
    return subprocess.run(
        command, cwd=repo, env=env, capture_output=True, text=True, check=False
    )


def _tree_cache_is_fresh(repo: Path, tmp_path: Path) -> bool:
    env = {**os.environ, "XDG_CACHE_HOME": str(tmp_path / "xdg")}
    result = subprocess.run(
        ["python3", "scripts/ci_tree_cache.py", "is-fresh", "chk_hook_units"],
        cwd=repo,
        env=env,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def test_a_mapped_change_runs_only_its_selected_tests(repo, impact_map, tmp_path):
    base, head = _append_and_commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert NARROWED_TO_ONE in result.stdout
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_failing_selected_test_fails_the_gate(repo, tmp_path):
    (repo / SELECTED).write_text("def test_selected():\n    assert False\n")
    _commit_all(repo, "red")
    # Built after the red commit, so the edited test predates the map.
    map_path = _write_map(tmp_path / "red-map.json", repo, [SELECTED])
    base, head = _append_and_commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(map_path))
    assert NARROWED_TO_ONE in result.stdout
    assert result.returncode == 1


def test_a_narrowed_green_run_does_not_record_the_tree_cache(
    repo, impact_map, tmp_path
):
    base, head = _append_and_commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert NARROWED_TO_ONE in result.stdout
    assert result.returncode == 0, result.stdout + result.stderr
    assert not _tree_cache_is_fresh(repo, tmp_path)


def test_a_full_green_run_records_the_tree_cache(repo, tmp_path):
    """Positive control for the test above: the cache does record here."""
    _git(repo, "rm", "-q", UNSELECTED_FAILING)
    head = _commit_all(repo, "green")
    result = _run(repo, tmp_path, head, head, CI_LOCAL_FULL="1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert _tree_cache_is_fresh(repo, tmp_path)


@pytest.mark.parametrize(
    ("env_extra", "reason"),
    [
        ({"CI_LOCAL_FULL": "1"}, "CI_LOCAL_FULL=1"),
        ({"CI_LOCAL_SHARD": "1/1"}, "CI_LOCAL_SHARD is set"),
        ({"CI_LOCAL_IMPACT_MAP": "/nonexistent"}, "no impact map"),
    ],
    ids=["opt-out", "shard", "no-map"],
)
def test_an_opt_out_runs_the_full_list_and_names_why(
    repo, impact_map, tmp_path, env_extra, reason
):
    base, head = _append_and_commit(repo, "scripts/widget.py")
    env = {"CI_LOCAL_IMPACT_MAP": str(impact_map), **env_extra}
    result = _run(repo, tmp_path, base, head, **env)
    assert FULL_SUITE + reason in result.stdout
    # The full list reaches the unselected, always-failing test.
    assert result.returncode == 1


def test_a_missing_push_range_runs_the_full_list(repo, impact_map, tmp_path):
    result = _run(repo, tmp_path, "", "", CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert FULL_SUITE + "no push range supplied" in result.stdout
    assert result.returncode == 1


def test_a_refusal_runs_the_full_list_with_its_reason(repo, impact_map, tmp_path):
    (repo / "scripts/unmapped.py").write_text("VALUE = 1\n")
    _commit_all(repo, "unmapped")
    base, head = _append_and_commit(repo, "scripts/unmapped.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert FULL_SUITE + "scripts/unmapped.py is absent" in result.stdout
    assert result.returncode == 1


def test_an_uncommitted_edit_counts_as_changed(repo, impact_map, tmp_path):
    base, head = _append_and_commit(repo, "scripts/widget.py")
    (repo / "scripts/unmapped.py").write_text("VALUE = 1\n")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert "scripts/unmapped.py is absent from the impact map" in result.stdout
    assert result.returncode == 1


def test_a_test_added_by_an_earlier_push_runs_the_full_list(repo, impact_map, tmp_path):
    """The push range alone holds only widget.py; the map's commit catches it."""
    (repo / "tests/scripts/test_new.py").write_text("def test_new():\n    pass\n")
    _commit_all(repo, "earlier push")
    base, head = _append_and_commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(impact_map))
    assert "tests/scripts/test_new.py is a test file" in result.stdout
    assert result.returncode == 1


@pytest.mark.parametrize("excluded", EXCLUDED)
def test_excluded_test_files_are_never_selected(repo, tmp_path, excluded):
    (repo / excluded).write_text("def test_x():\n    assert False\n")
    _commit_all(repo, "excluded")
    map_path = _write_map(tmp_path / "map.json", repo, [SELECTED, excluded])
    base, head = _append_and_commit(repo, "scripts/widget.py")
    result = _run(repo, tmp_path, base, head, CI_LOCAL_IMPACT_MAP=str(map_path))
    assert NARROWED_TO_ONE in result.stdout
    assert result.returncode == 0, result.stdout + result.stderr
