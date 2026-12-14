"""Every base-sync command behaves the same from a subdirectory as from the
repository root, including for files outside that subdirectory."""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sync_base_helpers import (
    UPDATE_KINDS,
    Repo,
    conflicting_edits,
    gh_stub,
    hermetic_git,
    in_progress,
    record_file,
    repo,
    resolve,
    run_cli,
    start,
    sync_base,
    tree_snapshot,
)

MARKED = "<<<<<<< HEAD\nleft in\n>>>>>>> main\n"

# The conflicted file sits above, or beside, the directory the command runs in.
CONFLICTED = pytest.mark.parametrize("name", ["f.txt", "d/f.txt"])


@pytest.fixture
def sub(repo) -> Path:
    made = repo.path / "sub"
    made.mkdir()
    return made


@UPDATE_KINDS
@CONFLICTED
def test_start_continue_and_finish_work_from_a_subdirectory(
    repo, sub, published, outcome, name
):
    conflicting_edits(repo, published, name)
    started = start(sub)
    assert (started.action, started.files) == ("conflict", (name,))
    assert sync_base.finish(sub).action == "in-progress"
    resolve(repo, MARKED, name)
    refused = sync_base.continue_update(sub)
    assert (refused.action, refused.files) == ("unresolved", (name,))
    assert in_progress(repo)
    resolve(repo, name=name)
    done = sync_base.continue_update(sub)
    assert (done.action, done.resolved_files) == (outcome, (name,))
    assert sync_base.finish(sub).action == "finished"
    assert not record_file(repo, repo.path).exists()


@UPDATE_KINDS
def test_abort_during_a_conflict_works_from_a_subdirectory(
    repo, sub, published, outcome
):
    own = conflicting_edits(repo, published)
    before = tree_snapshot(repo)
    assert start(sub).action == "conflict"
    result = sync_base.abort(sub)
    assert (result.action, result.pre_sha) == ("aborted", own)
    assert tree_snapshot(repo) == before


@UPDATE_KINDS
def test_abort_after_a_completed_update_works_from_a_subdirectory(
    repo, sub, published, outcome
):
    own = conflicting_edits(repo, published)
    assert start(sub).action == "conflict"
    resolve(repo)
    assert sync_base.continue_update(sub).action == outcome
    (repo.path / "README.md").write_text("edited while fixing tests\n")
    result = sync_base.abort(sub)
    assert (result.action, result.discarded_files) == ("aborted", ("README.md",))
    assert repo.git("rev-parse", "HEAD") == own
    assert repo.git("status", "--porcelain") == ""


def test_start_from_a_subdirectory_sees_a_dirty_file_outside_it(repo, sub):
    (repo.path / "README.md").write_text("changed\n")
    result = start(sub)
    assert (result.action, result.files) == ("stop-dirty", ("README.md",))


def cli(repo: Repo, cwd: Path, command: str) -> dict:
    return json.loads(run_cli(repo, command, cwd=cwd).stdout)


@UPDATE_KINDS
def test_cli_walks_an_update_from_a_subdirectory(repo, sub, published, outcome):
    conflicting_edits(repo, published)
    assert cli(repo, sub, "start")["action"] == "conflict"
    resolve(repo)
    done = cli(repo, sub, "continue")
    assert (done["action"], done["resolved_files"]) == (outcome, ["f.txt"])
    assert cli(repo, sub, "finish")["action"] == "finished"
