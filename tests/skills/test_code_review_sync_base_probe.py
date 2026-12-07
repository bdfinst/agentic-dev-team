"""probe() reads the branch-state snapshot from a real repository and ``gh``."""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import shutil
import subprocess

import pytest
from sync_base_helpers import (
    Repo,
    SyncRecord,
    conflict_repo,
    conflicting_branch,
    conflicting_edits,
    decide,
    default_base_ref,
    gh_stub,
    hermetic_git,
    make_repo,
    probe,
    repo,
    state_file,
    write_record,
)


def test_probe_reads_branch_and_head_sha(repo):
    state = probe(repo.path)
    assert (state.branch, state.head_sha) == (
        "feature/x",
        repo.git("rev-parse", "HEAD"),
    )
    assert not state.detached


def test_probe_reports_detached_head(repo):
    repo.git("checkout", "-q", "--detach")
    state = probe(repo.path)
    assert state.detached and state.branch is None


def test_probe_base_is_the_review_gate_base(repo):
    assert probe(repo.path).default_base == "origin/main"


def test_probe_base_matches_gate_when_only_origin_master_resolves(tmp_path):
    repo = make_repo(tmp_path, default="master", set_head=False)
    repo.git("switch", "-q", "-c", "feature/x")
    assert default_base_ref(repo.path) == "origin/master"
    assert probe(repo.path).default_base == "origin/master"


def test_probe_without_any_remote_default_skips_even_when_gh_fails(tmp_path, gh_stub):
    gh_stub.answer("fail")
    repo = Repo(tmp_path)
    repo.path.mkdir()
    repo.git("init", "-q", "-b", "feature/x")
    repo.commit("a.txt")
    state = probe(repo.path)
    assert state.default_base is None
    assert decide(state, None, None).reason == "no remote default"


def test_probe_outside_a_repository_is_detached_and_skips(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    state = probe(plain)
    assert state.branch is None
    assert decide(state, None, None).reason == "detached HEAD"


def test_probe_lists_unstaged_tracked_change_as_dirty(repo):
    (repo.path / "README.md").write_text("changed\n")
    assert probe(repo.path).dirty_files == ("README.md",)


def test_probe_lists_staged_tracked_change_as_dirty(repo):
    (repo.path / "README.md").write_text("changed\n")
    repo.git("add", "README.md")
    assert probe(repo.path).dirty_files == ("README.md",)


def test_probe_lists_a_file_once_when_staged_and_changed_again(repo):
    (repo.path / "README.md").write_text("one\n")
    repo.git("add", "README.md")
    (repo.path / "README.md").write_text("two\n")
    assert probe(repo.path).dirty_files == ("README.md",)


def test_probe_ignores_untracked_files(repo):
    (repo.path / "scratch.txt").write_text("new\n")
    assert probe(repo.path).dirty_files == ()


def test_probe_has_no_exemption_for_plans_or_memory_files(repo):
    repo.commit("plans/p.md")
    repo.commit(".claude/memory/m.md")
    for name in ("plans/p.md", ".claude/memory/m.md"):
        (repo.path / name).write_text("edited\n")
    assert probe(repo.path).dirty_files == (".claude/memory/m.md", "plans/p.md")


def test_probe_lists_a_deleted_tracked_file_as_dirty(repo):
    (repo.path / "README.md").unlink()
    assert probe(repo.path).dirty_files == ("README.md",)


def test_probe_fails_closed_when_git_diff_cannot_run(repo):
    (repo.path / ".git" / "index").write_bytes(b"not an index")
    state = probe(repo.path)
    assert state.dirty_files
    assert decide(state, None, None).action == "stop-dirty"


def test_probe_clean_tree_has_no_dirty_files(repo):
    assert probe(repo.path).dirty_files == ()


def test_probe_local_only_branch_has_no_published_signal(repo):
    state = probe(repo.path)
    assert not state.published
    assert (state.has_upstream, state.has_remote_branch, state.has_open_pr) == (
        False,
        False,
        False,
    )


def test_probe_sees_a_configured_upstream(repo):
    repo.git("push", "-q", "-u", "origin", "feature/x")
    assert probe(repo.path).has_upstream


def test_probe_branch_cut_from_origin_main_is_not_published(repo):
    repo.git("switch", "-q", "-c", "feature/z", "origin/main")
    assert repo.git("config", "--get", "branch.feature/z.merge") == "refs/heads/main"
    state = probe(repo.path)
    assert (state.has_upstream, state.published) == (False, False)
    assert decide(state, None, None).action == "rebase"


def test_probe_sees_an_upstream_whose_remote_branch_is_absent(repo):
    repo.git("config", "branch.feature/x.remote", "origin")
    repo.git("config", "branch.feature/x.merge", "refs/heads/feature/x")
    state = probe(repo.path)
    assert (state.has_upstream, state.has_remote_branch) == (True, False)


def test_probe_sees_a_remote_branch_without_an_upstream(repo):
    repo.git("push", "-q", "origin", "feature/x")
    state = probe(repo.path)
    assert (state.has_upstream, state.has_remote_branch) == (False, True)
    assert state.published


def test_probe_sees_an_open_pr_and_asks_gh_by_branch_with_argv(repo, gh_stub):
    gh_stub.answer("open")
    state = probe(repo.path)
    assert state.has_open_pr and state.published and not state.pr_lookup_failed
    assert gh_stub.args == [
        "pr",
        "list",
        "--head",
        "feature/x",
        "--state",
        "open",
        "--json",
        "number",
    ]


@pytest.mark.parametrize(
    "mode", ["fail", "garbage", "object"], ids=["exit-1", "not-json", "not-a-list"]
)
def test_probe_treats_a_failing_pr_lookup_as_published(repo, gh_stub, mode):
    gh_stub.answer(mode)
    state = probe(repo.path)
    assert (state.pr_lookup_failed, state.has_open_pr, state.published) == (
        True,
        False,
        True,
    )


def test_probe_treats_a_pr_lookup_that_times_out_as_published(repo, gh_stub):
    gh_stub.answer("hang")
    state = probe(repo.path, gh_timeout=0.2)
    assert (state.pr_lookup_failed, state.has_open_pr, state.published) == (
        True,
        False,
        True,
    )


def test_probe_treats_missing_gh_as_published(repo, monkeypatch, tmp_path):
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    (only_git / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(only_git))
    assert shutil.which("gh") is None
    state = probe(repo.path)
    assert state.pr_lookup_failed and state.published


def test_probe_does_not_ask_gh_when_detached(repo, gh_stub):
    repo.git("checkout", "-q", "--detach")
    assert not probe(repo.path).published
    assert not gh_stub.args_file.exists()


@pytest.mark.parametrize("linked", [False, True], ids=["clone", "linked-worktree"])
def test_probe_sees_a_rebase_in_progress(conflict_repo, linked):
    where = conflicting_branch(
        conflict_repo,
        "rebase",
        conflict_repo.path.parent / "linked" if linked else None,
    )
    state = probe(where)
    assert (state.rebase_in_progress, state.merge_in_progress) == (True, False)
    assert decide(state, None, None).action == "in-progress"
    if linked:
        assert not probe(conflict_repo.path).rebase_in_progress


def test_probe_sees_a_merge_in_progress(conflict_repo):
    conflicting_branch(conflict_repo, "merge")
    state = probe(conflict_repo.path)
    assert (state.rebase_in_progress, state.merge_in_progress) == (False, True)
    assert decide(state, None, None).action == "in-progress"


def test_probe_reports_no_interrupted_update_on_a_normal_branch(repo):
    state = probe(repo.path)
    assert (state.rebase_in_progress, state.merge_in_progress) == (False, False)


def test_probe_without_a_state_file_has_no_record(repo):
    assert probe(repo.path).record is None


def test_probe_state_file_matching_head_is_an_unverified_update(repo):
    head = repo.git("rev-parse", "HEAD")
    write_record(repo, repo.path, branch="feature/x", pre_sha="0" * 40, post_sha=head)
    state = probe(repo.path)
    assert state.record == SyncRecord("feature/x", head, "0" * 40)
    assert decide(state, None, None).action == "in-progress"


def test_probe_state_file_for_another_branch_is_stale(repo):
    head = repo.git("rev-parse", "HEAD")
    write_record(repo, repo.path, branch="other", post_sha=head)
    assert decide(probe(repo.path), None, None).action == "stale-state"


def test_probe_state_file_after_head_moved_is_stale(repo):
    old = repo.git("rev-parse", "HEAD")
    write_record(repo, repo.path, branch="feature/x", post_sha=old)
    repo.commit("later.txt")
    assert decide(probe(repo.path), None, None).action == "stale-state"


@pytest.mark.parametrize(
    "text", ["not json", "[]", '{"post_sha": "abc"}', '{"branch": 3}']
)
def test_probe_unreadable_state_file_is_stale_not_ignored(repo, text):
    state_file(repo, repo.path).write_text(text)
    assert decide(probe(repo.path), None, None).action == "stale-state"


def test_probe_finds_the_state_file_from_a_subdirectory(repo):
    head = repo.git("rev-parse", "HEAD")
    write_record(repo, repo.path, branch="feature/x", post_sha=head)
    sub = repo.path / "pkg"
    sub.mkdir()
    assert probe(sub).record == SyncRecord("feature/x", post_sha=head)


def test_probe_uses_the_per_worktree_state_file_in_a_linked_worktree(repo):
    linked = repo.path.parent / "linked"
    repo.git("worktree", "add", "-q", "-b", "feature/y", str(linked), "main")
    head = repo.git("rev-parse", "HEAD", cwd=linked)
    assert state_file(repo, linked).parent != repo.path / ".git"
    write_record(repo, linked, branch="feature/y", post_sha=head)
    assert probe(linked).record == SyncRecord("feature/y", post_sha=head)
    assert probe(repo.path).record is None


def interrupted_rebase(repo: Repo, backend: str, detached: bool) -> None:
    """Leave a conflicting rebase with the given backend in progress."""
    conflicting_edits(repo)
    if detached:
        repo.git("checkout", "-q", "--detach")
    done = subprocess.run(
        ["git", "rebase", backend, "origin/main"],
        cwd=repo.path,
        capture_output=True,
        check=False,
    )
    assert done.returncode != 0


@pytest.mark.parametrize("backend", ["--apply", "--merge"])
def test_probe_reads_the_branch_from_the_state_of_the_rebase_backend(repo, backend):
    interrupted_rebase(repo, backend, detached=False)
    state = probe(repo.path)
    assert (state.branch, state.rebase_in_progress) == ("feature/x", True)


@pytest.mark.parametrize("backend", ["--apply", "--merge"])
def test_probe_reads_no_branch_from_a_rebase_of_a_detached_head(repo, backend):
    interrupted_rebase(repo, backend, detached=True)
    state = probe(repo.path)
    assert (state.branch, state.rebase_in_progress) == (None, True)
