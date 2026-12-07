"""continue_update() finishes a resolved rebase or merge, and refuses while
conflicts or conflict markers remain.
"""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import json
import subprocess

import pytest
from sync_base_helpers import (
    BOTH_PUBLICATION_STATES,
    UPDATE_KINDS,
    Repo,
    conflicted_by_hand,
    conflicting_edits,
    gh_stub,
    hermetic_git,
    in_progress,
    is_ancestor,
    origin_refs,
    record_file,
    repo,
    resolve,
    start,
    sync_base,
    tree_snapshot,
    write_record,
)


@UPDATE_KINDS
def test_continue_finishes_a_resolved_conflict_and_lists_the_resolved_files(
    repo, published, outcome
):
    own = conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    tip = repo.git("rev-parse", "origin/main")
    refs = origin_refs(repo)
    resolve(repo)
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.resolved_files, result.pre_sha) == (
        outcome,
        ("f.txt",),
        own,
    )
    assert result.post_sha == repo.git("rev-parse", "HEAD")
    assert not in_progress(repo)
    assert is_ancestor(repo, tip)
    assert (repo.path / "f.txt").read_text() == "resolved\n"
    assert origin_refs(repo) == refs
    saved = json.loads(record_file(repo, repo.path).read_text())
    assert (saved["pre_sha"], saved["post_sha"]) == (own, result.post_sha)


def test_the_record_is_replaced_whole_and_never_rewritten_in_place(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    record = record_file(repo, repo.path)
    before = record.read_text()
    held = record.with_name("held-record")
    held.hardlink_to(record)
    resolve(repo)
    assert sync_base.continue_update(repo.path).action == "rebased"
    assert record.read_text() != before
    assert held.read_text() == before
    assert list(record.parent.glob(f"{record.name}.*")) == []


def test_continue_names_files_relative_to_the_repository_root_from_a_subdirectory(repo):
    conflicting_edits(repo, name="d/f.txt")
    assert start(repo.path).action == "conflict"
    resolve(repo, name="d/f.txt")
    result = sync_base.continue_update(repo.path / "d")
    assert (result.action, result.resolved_files) == ("rebased", ("d/f.txt",))


@BOTH_PUBLICATION_STATES
def test_continue_refuses_an_unmerged_path_and_leaves_the_update_in_progress(
    repo, published
):
    conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    before = tree_snapshot(repo)
    saved = record_file(repo, repo.path).read_text()
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.files) == ("unresolved", ("f.txt",))
    assert in_progress(repo)
    assert tree_snapshot(repo) == before
    assert record_file(repo, repo.path).read_text() == saved


@pytest.mark.parametrize(
    "marked",
    [
        "<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> main\n",
        "ok\n<<<<<<< HEAD\n",
        "ok\n>>>>>>> main\n",
        "ok\r\n<<<<<<<\r\n",
        "ok\n||||||| base\n",
    ],
    ids=["all-three", "start-only", "end-only", "crlf", "diff3-base"],
)
def test_continue_refuses_a_staged_file_with_conflict_markers(repo, marked):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo, marked)
    before = tree_snapshot(repo)
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.files) == ("unresolved", ("f.txt",))
    assert in_progress(repo)
    assert tree_snapshot(repo) == before


def test_continue_refuses_when_the_working_file_regained_markers_after_staging(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo)
    (repo.path / "f.txt").write_text("<<<<<<< HEAD\nback\n")
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.files) == ("unresolved", ("f.txt",))
    assert in_progress(repo)


@pytest.mark.parametrize(
    "text",
    [
        "a ======= b\n<<<<<<<<\n  >>>>>>> indented\n",
        "Title\n=======\n",
        "Title\r\n=======\r\n",
    ],
    ids=["inline-and-indented", "setext-heading", "setext-heading-crlf"],
)
def test_continue_does_not_mistake_marker_like_text_for_a_conflict(repo, text):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo, text)
    assert sync_base.continue_update(repo.path).action == "rebased"


def test_continue_refuses_markers_that_remain_only_in_the_staged_blob(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo, "<<<<<<< HEAD\nstill staged\n")
    (repo.path / "f.txt").write_text("clean\n")
    before = tree_snapshot(repo)
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.files) == ("unresolved", ("f.txt",))
    assert in_progress(repo)
    assert tree_snapshot(repo) == before


@UPDATE_KINDS
def test_continue_never_opens_the_editor_the_environment_names(
    repo, monkeypatch, published, outcome
):
    conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    resolve(repo)
    monkeypatch.setenv("GIT_EDITOR", "false")
    assert sync_base.continue_update(repo.path).action == outcome
    assert not in_progress(repo)


def two_commit_conflict(repo: Repo) -> str:
    """A branch whose two commits each conflict with ``origin/main``."""
    repo.git("switch", "-q", "main")
    repo.commit("f.txt", "base\n")
    repo.commit("g.txt", "base\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-C", "feature/x")
    repo.commit("f.txt", "feature f\n")
    own = repo.commit("g.txt", "feature g\n")
    repo.git("switch", "-q", "main")
    repo.commit("f.txt", "main f\n")
    repo.commit("g.txt", "main g\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "feature/x")
    return own


def test_continue_reports_the_next_commit_that_conflicts(repo):
    own = two_commit_conflict(repo)
    first = start(repo.path)
    assert (first.action, first.files) == ("conflict", ("f.txt",))
    resolve(repo, "f resolved\n", "f.txt")
    second = sync_base.continue_update(repo.path)
    assert (second.action, second.files, second.pre_sha) == (
        "conflict",
        ("g.txt",),
        own,
    )
    assert second.resolved_files == ("f.txt",)
    assert in_progress(repo)
    resolve(repo, "g resolved\n", "g.txt")
    done = sync_base.continue_update(repo.path)
    assert done.action == "rebased"
    assert done.resolved_files == ("f.txt", "g.txt")
    assert not in_progress(repo)


def modify_delete_conflict(repo: Repo, published: bool) -> None:
    """``feature/x`` deletes a file that ``origin/main`` edits."""
    repo.git("switch", "-q", "main")
    repo.commit("f.txt", "base\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-C", "feature/x")
    repo.git("rm", "-q", "f.txt")
    repo.git("commit", "-q", "-m", "delete f.txt")
    if published:
        repo.git("push", "-q", "-u", "origin", "feature/x")
    repo.git("switch", "-q", "main")
    repo.commit("f.txt", "main\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "feature/x")


@UPDATE_KINDS
def test_continue_finishes_a_modify_delete_conflict_resolved_by_removal(
    repo, published, outcome
):
    modify_delete_conflict(repo, published)
    assert start(repo.path).action == "conflict"
    repo.git("rm", "-q", "f.txt")
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.resolved_files) == (outcome, ("f.txt",))
    assert not (repo.path / "f.txt").exists()
    assert not in_progress(repo)


def test_continue_finishes_a_rebase_whose_resolution_leaves_the_commit_empty(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo, "main\n")
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.resolved_files) == ("rebased", ("f.txt",))
    assert result.post_sha == repo.git("rev-parse", "origin/main")
    assert not in_progress(repo)


def test_continue_with_nothing_in_progress_changes_nothing(repo):
    before = tree_snapshot(repo)
    result = sync_base.continue_update(repo.path)
    assert result.action == "nothing-to-continue"
    assert tree_snapshot(repo) == before
    assert not record_file(repo, repo.path).exists()


def test_continue_after_the_update_already_completed_is_nothing_to_continue(repo):
    conflicting_edits(repo)
    start(repo.path)
    resolve(repo)
    sync_base.continue_update(repo.path)
    saved = record_file(repo, repo.path).read_text()
    assert sync_base.continue_update(repo.path).action == "nothing-to-continue"
    assert record_file(repo, repo.path).read_text() == saved


def test_continue_reports_a_failed_finish_without_unmerged_paths_as_an_error(repo):
    conflicting_edits(repo, published=True)
    assert start(repo.path).action == "conflict"
    resolve(repo)
    hook = repo.path / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho commit refused >&2\nexit 1\n")
    hook.chmod(0o755)
    result = sync_base.continue_update(repo.path)
    assert result.action == "error"
    assert "commit refused" in result.error
    assert in_progress(repo)
    assert "post_sha" not in json.loads(record_file(repo, repo.path).read_text())


def test_continue_finishes_a_resolved_binary_file_without_crashing(repo):
    def write_and_commit(side: str) -> None:
        (repo.path / "b.bin").write_bytes(b"\xff\xfe\x00" + side.encode() + b"\x80\n")
        repo.git("add", "b.bin")
        repo.git("commit", "-q", "-m", f"{side} bin")

    repo.git("switch", "-q", "main")
    write_and_commit("base")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-C", "feature/x")
    write_and_commit("feature")
    repo.git("switch", "-q", "main")
    write_and_commit("main")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "feature/x")
    assert start(repo.path).action == "conflict"
    repo.git("checkout", "--theirs", "b.bin")
    repo.git("add", "b.bin")
    staged = subprocess.run(
        ["git", "show", ":b.bin"], cwd=repo.path, capture_output=True, check=True
    ).stdout
    with pytest.raises(UnicodeDecodeError):
        staged.decode()
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.resolved_files) == ("rebased", ("b.bin",))


def test_continue_ignores_a_record_of_another_branch(repo):
    conflicted_by_hand(repo)
    write_record(repo, repo.path, branch="other", pre_sha="b" * 40)
    saved = record_file(repo, repo.path).read_text()
    resolve(repo)
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.pre_sha) == ("rebased", None)
    assert record_file(repo, repo.path).read_text() == saved


def test_continue_fails_closed_when_the_index_cannot_be_read(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo, "<<<<<<< HEAD\nstill marked\n")
    head = repo.git("rev-parse", "HEAD")
    index = repo.path / ".git" / "index"
    index.write_bytes(b"not an index")
    result = sync_base.continue_update(repo.path)
    assert result.action == "error"
    assert result.exit_code != 0
    assert result.error
    assert in_progress(repo)
    assert repo.git("rev-parse", "HEAD") == head
    assert index.read_bytes() == b"not an index"


def test_continue_fails_closed_when_unmerged_paths_cannot_be_listed(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    before = tree_snapshot(repo)
    # An unreadable order file makes a ``git diff`` that has output fail.
    repo.git("config", "diff.orderFile", str(repo.path / "missing-order-file"))
    result = sync_base.continue_update(repo.path)
    assert result.action == "error"
    assert "orderfile" in result.error
    assert in_progress(repo)
    repo.git("config", "--unset", "diff.orderFile")
    assert tree_snapshot(repo) == before


def test_continue_with_an_unreadable_state_file_finishes_and_leaves_it_alone(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    record_file(repo, repo.path).write_text("not json")
    resolve(repo)
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.pre_sha) == ("rebased", None)
    assert record_file(repo, repo.path).read_text() == "not json"
