"""finish() drops the state file; abort() restores the pre-update commit and tree."""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import json

import pytest
from sync_base_helpers import (
    BOTH_PUBLICATION_STATES,
    UPDATE_KINDS,
    behind_main,
    completed_update,
    conflicted_by_hand,
    conflicting_branch,
    conflicting_edits,
    decide,
    gh_stub,
    hermetic_git,
    in_progress,
    main_repo,
    origin_refs,
    probe,
    record_file,
    repo,
    resolve,
    start,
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
    assert not record_file(repo, repo.path).exists()
    assert decide(probe(repo.path), None, None).action != "in-progress"
    assert start(repo.path).action == "up-to-date"


def test_finish_with_no_state_file_is_nothing_to_finish(repo):
    result = sync_base.finish(repo.path)
    assert result.action == "nothing-to-finish"


@BOTH_PUBLICATION_STATES
def test_abort_during_a_conflict_restores_head_and_tree_exactly(repo, published):
    own = conflicting_edits(repo, published)
    before = tree_snapshot(repo)
    refs = origin_refs(repo)
    assert start(repo.path).action == "conflict"
    assert in_progress(repo)
    result = sync_base.abort(repo.path)
    assert (result.action, result.pre_sha) == ("aborted", own)
    assert tree_snapshot(repo) == before
    assert origin_refs(repo) == refs
    assert repo.git("branch", "--show-current") == "feature/x"
    assert not in_progress(repo)
    assert not record_file(repo, repo.path).exists()


@UPDATE_KINDS
def test_abort_after_a_completed_update_restores_the_pre_update_commit(
    repo, published, outcome
):
    own = conflicting_edits(repo, published)
    before = tree_snapshot(repo)
    refs = origin_refs(repo)
    start(repo.path)
    resolve(repo)
    assert sync_base.continue_update(repo.path).action == outcome
    result = sync_base.abort(repo.path)
    assert (result.action, result.discarded_files) == ("aborted", ())
    assert tree_snapshot(repo) == before
    assert origin_refs(repo) == refs
    assert repo.git("rev-parse", "HEAD") == own
    assert repo.git("branch", "--show-current") == "feature/x"
    assert not record_file(repo, repo.path).exists()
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
    repo.git("add", "README.md")
    (repo.path / "f.txt").write_text("also edited\n")
    assert repo.git("diff", "--cached", "--name-only") == "README.md"
    assert repo.git("diff", "--name-only") == "f.txt"
    result = sync_base.abort(repo.path)
    assert (result.action, result.discarded_files) == (
        "aborted",
        ("README.md", "f.txt"),
    )
    assert repo.git("rev-parse", "HEAD") == own
    assert repo.git("status", "--porcelain") == ""


def test_abort_refuses_when_a_commit_was_made_after_the_update(repo):
    completed = completed_update(repo)
    newer = repo.commit("review-fix.txt")
    saved = record_file(repo, repo.path).read_text()
    result = sync_base.abort(repo.path)
    assert result.action == "stale-state"
    assert completed.post_sha in result.reason
    assert repo.git("rev-parse", "HEAD") == newer
    assert (repo.path / "review-fix.txt").exists()
    assert record_file(repo, repo.path).read_text() == saved


def test_abort_refuses_when_a_different_branch_is_checked_out_at_the_same_commit(repo):
    completed = completed_update(repo)
    repo.git("switch", "-q", "-c", "other")
    before = tree_snapshot(repo)
    saved = record_file(repo, repo.path).read_text()
    result = sync_base.abort(repo.path)
    assert result.action == "stale-state"
    assert completed.post_sha in result.reason
    assert tree_snapshot(repo) == before
    assert repo.git("branch", "--show-current") == "other"
    assert record_file(repo, repo.path).read_text() == saved


def test_abort_refuses_a_state_file_whose_pre_sha_is_not_a_commit_id(repo):
    completed_update(repo)
    path = record_file(repo, repo.path)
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


def test_abort_clears_the_record_left_by_an_update_that_never_completed(repo):
    own = conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    repo.git("rebase", "--abort")
    result = sync_base.abort(repo.path)
    assert result.action == "aborted"
    assert repo.git("rev-parse", "HEAD") == own
    assert not record_file(repo, repo.path).exists()


def hand_aborted_update(repo) -> str:
    """A record of an update that never completed; HEAD is back at ``pre_sha``."""
    own = conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    repo.git("rebase", "--abort")
    return own


@pytest.mark.parametrize(
    "move",
    [
        lambda repo: repo.commit("later.txt"),
        lambda repo: repo.git("switch", "-q", "-c", "other"),
    ],
    ids=["head-moved", "other-branch"],
)
def test_abort_refuses_a_never_completed_record_the_repository_has_left(repo, move):
    own = hand_aborted_update(repo)
    move(repo)
    before = tree_snapshot(repo)
    branch = repo.git("branch", "--show-current")
    saved = record_file(repo, repo.path).read_text()
    result = sync_base.abort(repo.path)
    assert (result.action, result.pre_sha) == ("stale-state", own)
    assert tree_snapshot(repo) == before
    assert repo.git("branch", "--show-current") == branch
    assert record_file(repo, repo.path).read_text() == saved


@pytest.mark.parametrize("remote_default", [True, False])
def test_abort_never_resets_the_default_branch(main_repo, remote_default):
    if not remote_default:
        main_repo.git("remote", "remove", "origin")
    older = main_repo.git("rev-parse", "HEAD")
    tip = main_repo.commit("kept.txt")
    write_record(main_repo, main_repo.path, branch="main", pre_sha=older, post_sha=tip)
    saved = record_file(main_repo, main_repo.path).read_text()
    result = sync_base.abort(main_repo.path)
    assert result.action == "stale-state"
    assert main_repo.git("rev-parse", "HEAD") == tip
    assert (main_repo.path / "kept.txt").exists()
    assert record_file(main_repo, main_repo.path).read_text() == saved


def test_abort_in_a_linked_worktree_leaves_the_main_clone_alone(main_repo):
    linked = main_repo.path.parent / "linked"
    where = conflicting_branch(main_repo, "rebase", linked)
    main_head = main_repo.git("rev-parse", "HEAD")
    write_record(
        main_repo,
        where,
        branch="feature/y",
        pre_sha=main_repo.git("rev-parse", "feature/y", cwd=where),
        action="rebase",
        base="origin/main",
    )
    assert sync_base.abort(where).action == "aborted"
    assert main_repo.git("rev-parse", "HEAD") == main_head
    assert not probe(where).rebase_in_progress


def test_abort_leaves_an_update_it_did_not_start_when_the_record_is_another_branchs(
    repo,
):
    conflicted_by_hand(repo)
    write_record(repo, repo.path, branch="other", pre_sha="b" * 40)
    saved = record_file(repo, repo.path).read_text()
    before = tree_snapshot(repo)
    result = sync_base.abort(repo.path)
    assert result.action == "stale-state"
    assert in_progress(repo)
    assert tree_snapshot(repo) == before
    assert record_file(repo, repo.path).read_text() == saved


@BOTH_PUBLICATION_STATES
def test_abort_leaves_an_update_it_did_not_start_when_nothing_is_recorded(
    repo, published
):
    conflicted_by_hand(repo, published)
    before = tree_snapshot(repo)
    result = sync_base.abort(repo.path)
    assert result.action == "nothing-to-abort"
    assert in_progress(repo)
    assert tree_snapshot(repo) == before


@BOTH_PUBLICATION_STATES
def test_finish_refuses_while_the_update_is_still_in_progress(repo, published):
    conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    saved = record_file(repo, repo.path).read_text()
    result = sync_base.finish(repo.path)
    assert result.action == "in-progress"
    assert in_progress(repo)
    assert record_file(repo, repo.path).read_text() == saved
