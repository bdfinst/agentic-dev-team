"""abort() and finish() report a git failure, a restore that did not land, and
an unreadable state file instead of claiming the branch was restored."""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

from pathlib import Path

from sync_base_helpers import (
    BOTH_PUBLICATION_STATES,
    Repo,
    completed_update,
    conflicted_by_hand,
    conflicting_edits,
    gh_stub,
    hermetic_git,
    in_progress,
    record_file,
    repo,
    start,
    sync_base,
    tree_snapshot,
    write_record,
)


def lock_index(repo: Repo) -> None:
    """Make every git command that writes the index fail, as a concurrent git would."""
    (repo.path / ".git" / "index.lock").write_text("")


@BOTH_PUBLICATION_STATES
def test_abort_reports_a_failed_native_abort_and_leaves_the_update_in_progress(
    repo, published
):
    conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    saved = record_file(repo, repo.path).read_text()
    lock_index(repo)
    result = sync_base.abort(repo.path)
    assert result.action == "error"
    assert "index.lock" in result.error
    assert result.exit_code != 0
    assert in_progress(repo)
    assert record_file(repo, repo.path).read_text() == saved


def test_abort_reports_a_failed_reset_and_keeps_the_completed_update(repo):
    completed = completed_update(repo)
    saved = record_file(repo, repo.path).read_text()
    lock_index(repo)
    result = sync_base.abort(repo.path)
    assert result.action == "error"
    assert "index.lock" in result.error
    assert repo.git("rev-parse", "HEAD") == completed.post_sha
    assert record_file(repo, repo.path).read_text() == saved


def test_abort_errors_when_the_native_abort_lands_on_another_commit_than_recorded(
    repo,
):
    own = conflicted_by_hand(repo)
    write_record(repo, repo.path, branch="feature/x", pre_sha="b" * 40)
    saved = record_file(repo, repo.path).read_text()
    result = sync_base.abort(repo.path)
    assert (result.action, result.pre_sha) == ("error", "b" * 40)
    assert "differs from the pre-update state" in result.error
    assert repo.git("rev-parse", "HEAD") == own
    assert record_file(repo, repo.path).read_text() == saved


def add_submodule(repo: Repo) -> Path:
    """Add a submodule on ``main`` and push it; returns the submodule checkout."""
    source = repo.path.parent / "sub-source"
    source.mkdir()
    repo.git("init", "-q", "-b", "main", cwd=source)
    (source / "s.txt").write_text("s\n")
    repo.git("add", "s.txt", cwd=source)
    repo.git("commit", "-q", "-m", "s", cwd=source)
    repo.git("switch", "-q", "main")
    repo.git(
        "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), "sub"
    )
    repo.git("commit", "-q", "-m", "add submodule")
    repo.git("push", "-q", "origin", "main")
    return repo.path / "sub"


def test_abort_errors_when_a_tracked_change_survives_the_reset(repo):
    sub = add_submodule(repo)
    completed = completed_update(repo)
    assert completed.action == "rebased"
    repo.git("commit", "-q", "--allow-empty", "-m", "work in the submodule", cwd=sub)
    saved = record_file(repo, repo.path).read_text()
    result = sync_base.abort(repo.path)
    assert result.action == "error"
    assert "differs from the pre-update state" in result.error
    assert record_file(repo, repo.path).read_text() == saved


def test_finish_drops_an_unreadable_state_file(repo):
    record_file(repo, repo.path).write_text("not json")
    assert sync_base.finish(repo.path).action == "finished"
    assert not record_file(repo, repo.path).exists()


def test_abort_with_an_unreadable_state_file_and_nothing_in_progress_is_stale(repo):
    record_file(repo, repo.path).write_text("not json")
    before = tree_snapshot(repo)
    assert sync_base.abort(repo.path).action == "stale-state"
    assert tree_snapshot(repo) == before
    assert record_file(repo, repo.path).read_text() == "not json"


def test_abort_leaves_an_update_in_progress_alone_when_the_state_file_is_unreadable(
    repo,
):
    conflicted_by_hand(repo)
    record_file(repo, repo.path).write_text("not json")
    before = tree_snapshot(repo)
    assert sync_base.abort(repo.path).action == "stale-state"
    assert in_progress(repo)
    assert tree_snapshot(repo) == before
    assert record_file(repo, repo.path).read_text() == "not json"
