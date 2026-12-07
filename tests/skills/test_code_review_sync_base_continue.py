"""continue_update() finishes a resolved rebase or merge, and refuses while
conflicts or conflict markers remain.
"""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import json
import subprocess

import pytest
from sync_base_helpers import (
    UPDATE_KINDS,
    Repo,
    conflicted_by_hand,
    conflicting_edits,
    gh_stub,
    hermetic_git,
    in_progress,
    is_ancestor,
    repo,
    resolve,
    start,
    state_file,
    sync_base,
    sync_base_git,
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
    saved = json.loads(state_file(repo, repo.path).read_text())
    assert (saved["pre_sha"], saved["post_sha"]) == (own, result.post_sha)


def test_continue_names_files_relative_to_the_repository_root_from_a_subdirectory(repo):
    conflicting_edits(repo, name="d/f.txt")
    assert start(repo.path).action == "conflict"
    resolve(repo, name="d/f.txt")
    result = sync_base.continue_update(repo.path / "d")
    assert (result.action, result.resolved_files) == ("rebased", ("d/f.txt",))


@UPDATE_KINDS
def test_continue_refuses_an_unmerged_path_and_leaves_the_update_in_progress(
    repo, published, outcome
):
    conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    before = tree_snapshot(repo)
    saved = state_file(repo, repo.path).read_text()
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.files) == ("unresolved", ("f.txt",))
    assert in_progress(repo)
    assert tree_snapshot(repo) == before
    assert state_file(repo, repo.path).read_text() == saved


@pytest.mark.parametrize(
    "marked",
    [
        "<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> main\n",
        "ok\n<<<<<<< HEAD\n",
        "ok\n=======\n",
        "ok\n>>>>>>> main\n",
        "ok\r\n=======\r\n",
        "ok\n||||||| base\n",
    ],
    ids=["all-three", "start-only", "middle-only", "end-only", "crlf", "diff3-base"],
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


def test_continue_does_not_mistake_marker_like_text_for_a_conflict(repo):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo, "a ======= b\n<<<<<<<<\n  >>>>>>> indented\n")
    assert sync_base.continue_update(repo.path).action == "rebased"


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


def test_continue_with_nothing_in_progress_changes_nothing(repo):
    before = tree_snapshot(repo)
    result = sync_base.continue_update(repo.path)
    assert result.action == "nothing-to-continue"
    assert tree_snapshot(repo) == before
    assert not state_file(repo, repo.path).exists()


def test_continue_after_the_update_already_completed_is_nothing_to_continue(repo):
    conflicting_edits(repo)
    start(repo.path)
    resolve(repo)
    sync_base.continue_update(repo.path)
    saved = state_file(repo, repo.path).read_text()
    assert sync_base.continue_update(repo.path).action == "nothing-to-continue"
    assert state_file(repo, repo.path).read_text() == saved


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
    assert "post_sha" not in json.loads(state_file(repo, repo.path).read_text())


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
    saved = state_file(repo, repo.path).read_text()
    resolve(repo)
    result = sync_base.continue_update(repo.path)
    assert (result.action, result.pre_sha) == ("rebased", None)
    assert state_file(repo, repo.path).read_text() == saved


def failing_git(monkeypatch, *prefix: str) -> None:
    """Make ``git <prefix> ...`` exit 1 with a message; other commands run for real."""
    real = sync_base_git._git

    def wrapper(cwd, *args):
        if args[: len(prefix)] == prefix:
            return subprocess.CompletedProcess(
                args, 1, stdout="", stderr="simulated git failure"
            )
        return real(cwd, *args)

    monkeypatch.setattr(sync_base_git, "_git", wrapper)


@pytest.mark.parametrize(
    "failing",
    [("ls-files", "--resolve-undo"), ("rev-parse", "--show-toplevel")],
    ids=["resolve-undo", "toplevel"],
)
def test_continue_fails_closed_when_a_safety_check_cannot_run(
    repo, monkeypatch, failing
):
    conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    resolve(repo, "<<<<<<< HEAD\nstill marked\n")
    before = tree_snapshot(repo)
    failing_git(monkeypatch, *failing)
    result = sync_base.continue_update(repo.path)
    assert result.action == "error"
    assert "simulated git failure" in result.error
    assert in_progress(repo)
    assert tree_snapshot(repo) == before
