"""finish() drops the state file; abort() restores the pre-update commit and tree."""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import json

import pytest
from sync_base_helpers import (
    UPDATE_KINDS,
    Repo,
    behind_main,
    conflict_repo,
    conflicted_by_hand,
    conflicting_branch,
    conflicting_edits,
    decide,
    gh_stub,
    hermetic_git,
    in_progress,
    probe,
    repo,
    resolve,
    start,
    state_file,
    sync_base,
    tree_snapshot,
    write_record,
)


def test_finish_clears_the_state_and_the_next_decision_is_not_in_progress(repo):
    conflicting_edits(repo)
    start(repo.path)
    resolve(repo)
    sync_base.continue_update(repo.path)
    assert decide(probe(repo.path), None, None).action == "in-progress"
    result = sync_base.finish(repo.path)
    assert result.action == "finished"
    assert not state_file(repo, repo.path).exists()
    assert decide(probe(repo.path), None, None).action != "in-progress"
    assert start(repo.path).action == "up-to-date"


def test_finish_with_no_state_file_is_nothing_to_finish(repo):
    result = sync_base.finish(repo.path)
    assert result.action == "nothing-to-finish"


@pytest.mark.parametrize(
    ("published", "update"),
    [(False, "rebase"), (True, "merge")],
    ids=["rebase", "merge"],
)
def test_abort_during_a_conflict_restores_head_and_tree_exactly(
    repo, published, update
):
    own = conflicting_edits(repo, published)
    before = tree_snapshot(repo)
    assert start(repo.path).action == "conflict"
    assert in_progress(repo)
    result = sync_base.abort(repo.path)
    assert (result.action, result.pre_sha) == ("aborted", own)
    assert tree_snapshot(repo) == before
    assert repo.git("branch", "--show-current") == "feature/x"
    assert not in_progress(repo)
    assert not state_file(repo, repo.path).exists()


@UPDATE_KINDS
def test_abort_after_a_completed_update_restores_the_pre_update_commit(
    repo, published, outcome
):
    own = conflicting_edits(repo, published)
    before = tree_snapshot(repo)
    start(repo.path)
    resolve(repo)
    assert sync_base.continue_update(repo.path).action == outcome
    result = sync_base.abort(repo.path)
    assert (result.action, result.discarded_files) == ("aborted", ())
    assert tree_snapshot(repo) == before
    assert repo.git("rev-parse", "HEAD") == own
    assert repo.git("branch", "--show-current") == "feature/x"
    assert not state_file(repo, repo.path).exists()
    assert (repo.path / "f.txt").read_text() == "feature\n"


def test_abort_after_a_clean_update_restores_the_pre_update_commit(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    assert start(repo.path).action == "rebased"
    assert sync_base.abort(repo.path).action == "aborted"
    assert repo.git("rev-parse", "HEAD") == own
    assert not (repo.path / "landed.txt").exists()


def test_abort_names_the_uncommitted_edits_it_discards(repo):
    own = conflicting_edits(repo)
    start(repo.path)
    resolve(repo)
    sync_base.continue_update(repo.path)
    (repo.path / "README.md").write_text("edited while fixing tests\n")
    repo.git("add", "f.txt")
    (repo.path / "f.txt").write_text("also edited\n")
    result = sync_base.abort(repo.path)
    assert (result.action, result.discarded_files) == (
        "aborted",
        ("README.md", "f.txt"),
    )
    assert repo.git("rev-parse", "HEAD") == own
    assert repo.git("status", "--porcelain") == ""


def completed_update(repo: Repo) -> sync_base.SyncResult:
    conflicting_edits(repo)
    start(repo.path)
    resolve(repo)
    return sync_base.continue_update(repo.path)


def test_abort_refuses_when_a_commit_was_made_after_the_update(repo):
    completed = completed_update(repo)
    newer = repo.commit("review-fix.txt")
    saved = state_file(repo, repo.path).read_text()
    result = sync_base.abort(repo.path)
    assert result.action == "stale-state"
    assert completed.post_sha in result.reason
    assert repo.git("rev-parse", "HEAD") == newer
    assert (repo.path / "review-fix.txt").exists()
    assert state_file(repo, repo.path).read_text() == saved


def test_abort_refuses_when_a_different_branch_is_checked_out_at_the_same_commit(repo):
    completed = completed_update(repo)
    repo.git("switch", "-q", "-c", "other")
    before = tree_snapshot(repo)
    saved = state_file(repo, repo.path).read_text()
    result = sync_base.abort(repo.path)
    assert result.action == "stale-state"
    assert completed.post_sha in result.reason
    assert tree_snapshot(repo) == before
    assert repo.git("branch", "--show-current") == "other"
    assert state_file(repo, repo.path).read_text() == saved


def test_abort_refuses_a_state_file_whose_pre_sha_is_not_a_commit_id(repo):
    completed_update(repo)
    path = state_file(repo, repo.path)
    saved = json.loads(path.read_text())
    path.write_text(json.dumps({**saved, "pre_sha": "--help"}))
    head = repo.git("rev-parse", "HEAD")
    assert sync_base.abort(repo.path).action == "stale-state"
    assert repo.git("rev-parse", "HEAD") == head


def test_abort_with_nothing_recorded_changes_nothing(repo):
    before = tree_snapshot(repo)
    result = sync_base.abort(repo.path)
    assert result.action == "nothing-to-abort"
    assert tree_snapshot(repo) == before


def test_abort_clears_the_state_left_by_an_update_that_never_started(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    hook = repo.path / ".git" / "hooks" / "pre-rebase"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    assert start(repo.path).action == "error"
    result = sync_base.abort(repo.path)
    assert result.action == "aborted"
    assert repo.git("rev-parse", "HEAD") == own
    assert not state_file(repo, repo.path).exists()


def test_abort_in_a_linked_worktree_leaves_the_main_clone_alone(conflict_repo):
    linked = conflict_repo.path.parent / "linked"
    where = conflicting_branch(conflict_repo, "rebase", linked)
    main_head = conflict_repo.git("rev-parse", "HEAD")
    write_record(
        conflict_repo,
        where,
        branch="feature/y",
        pre_sha=conflict_repo.git("rev-parse", "feature/y", cwd=where),
        action="rebase",
        base="origin/main",
    )
    assert sync_base.abort(where).action == "aborted"
    assert conflict_repo.git("rev-parse", "HEAD") == main_head
    assert not probe(where).rebase_in_progress


def test_abort_leaves_an_update_it_did_not_start_when_the_record_is_another_branchs(
    repo,
):
    conflicted_by_hand(repo)
    write_record(repo, repo.path, branch="other", pre_sha="b" * 40)
    saved = state_file(repo, repo.path).read_text()
    before = tree_snapshot(repo)
    result = sync_base.abort(repo.path)
    assert result.action == "stale-state"
    assert in_progress(repo)
    assert tree_snapshot(repo) == before
    assert state_file(repo, repo.path).read_text() == saved


@UPDATE_KINDS
def test_abort_leaves_an_update_it_did_not_start_when_nothing_is_recorded(
    repo, published, outcome
):
    conflicted_by_hand(repo, published)
    before = tree_snapshot(repo)
    result = sync_base.abort(repo.path)
    assert result.action == "nothing-to-abort"
    assert in_progress(repo)
    assert tree_snapshot(repo) == before


@UPDATE_KINDS
def test_finish_refuses_while_the_update_is_still_in_progress(repo, published, outcome):
    conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    saved = state_file(repo, repo.path).read_text()
    result = sync_base.finish(repo.path)
    assert result.action == "in-progress"
    assert in_progress(repo)
    assert state_file(repo, repo.path).read_text() == saved
