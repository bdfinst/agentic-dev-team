"""Base sync and the review gate agree on the base, and a conflict-resolved
update is the only one that changes the gate hash.
"""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import subprocess
import sys

import pytest
from skill_doc_helpers import PLUGIN_ROOT
from sync_base_helpers import (
    UPDATE_KINDS,
    Repo,
    behind_main,
    branch_diff_gate_hash,
    conflicting_edits,
    default_base_ref,
    gh_stub,
    hermetic_git,
    is_ancestor,
    probe,
    repo,
    resolve,
    start,
    sync_base,
)


def branch_files(repo: Repo, base: str) -> list[str]:
    """The file list a ``--since <base>`` review would target."""
    return repo.git("diff", "--name-only", f"{base}...HEAD").splitlines()


def gate_hash(repo: Repo) -> str:
    """The PR-time gate hash, against the base the gate itself resolves."""
    base = default_base_ref(repo.path)
    assert base is not None
    return branch_diff_gate_hash(base, repo.path)


@UPDATE_KINDS
def test_a_clean_update_leaves_the_branch_files_and_gate_hash_unchanged(
    behind_main, published, outcome
):
    repo = behind_main
    if published:
        repo.git("push", "-q", "-u", "origin", "feature/x")
    repo.commit("own.txt")
    files_before, hash_before = branch_files(repo, "origin/main"), gate_hash(repo)
    assert files_before == ["own.txt"]
    assert start(repo.path).action == outcome
    assert (repo.path / "landed.txt").exists()
    assert branch_files(repo, "origin/main") == files_before
    assert gate_hash(repo) == hash_before


@UPDATE_KINDS
def test_a_conflict_resolved_update_changes_the_gate_hash_and_it_is_reproducible(
    repo, published, outcome
):
    conflicting_edits(repo, published)
    hash_before = gate_hash(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo)
    assert sync_base.continue_update(repo.path).action == outcome
    hash_after = gate_hash(repo)
    writer = run_hash_cli(repo, "--branch-diff")
    assert hash_after != hash_before
    assert writer.returncode == 0
    assert writer.stdout.strip() == hash_after == gate_hash(repo)


def run_hash_cli(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    """The gate writer's CLI (``review_gate_hash.py``), run inside the clone."""
    script = PLUGIN_ROOT / "hooks" / "lib" / "review_gate_hash.py"
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=repo.path,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def stale_local_main(repo) -> Repo:
    """A feature commit, ``origin/main`` ahead by a landed file, local ``main`` behind."""
    repo.commit("own.txt")
    other = repo.path.parent / "other"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(other)], check=True)
    (other / "landed.txt").write_text("x\n")
    repo.git("add", "landed.txt", cwd=other)
    repo.git("commit", "-q", "-m", "landed", cwd=other)
    repo.git("push", "-q", "origin", "main", cwd=other)
    return repo


def test_since_main_updates_the_branch_onto_the_remote_default(stale_local_main):
    repo = stale_local_main
    assert start(repo.path, since_ref="main").action == "rebased"
    assert is_ancestor(repo, "origin/main")


def test_since_main_resolves_to_the_remote_base_not_the_stale_local_main(
    stale_local_main,
):
    resolved = sync_base.resolve_since(probe(stale_local_main.path), "main")
    assert resolved == "origin/main"


def test_the_resolved_since_base_lists_the_files_the_gate_base_lists(
    stale_local_main,
):
    repo = stale_local_main
    start(repo.path, since_ref="main")
    resolved = sync_base.resolve_since(probe(repo.path), "main")
    assert branch_files(repo, resolved) == branch_files(
        repo, default_base_ref(repo.path)
    )


def test_a_stale_local_main_would_list_the_landed_file_as_a_branch_change(
    stale_local_main,
):
    repo = stale_local_main
    start(repo.path, since_ref="main")
    assert branch_files(repo, "main") == ["landed.txt", "own.txt"]
