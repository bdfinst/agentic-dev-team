"""start() fetches and then rebases or merges the branch onto origin/<default>."""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import json
import subprocess

import pytest
from sync_base_helpers import (
    behind_main,
    conflicting_edits,
    during_fetch,
    gh_stub,
    hermetic_git,
    is_ancestor,
    origin_refs,
    probe,
    record_file,
    repo,
    start,
    sync_base,
)


def test_start_rebases_a_local_only_branch_onto_origin_main(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    tip = repo.git("rev-parse", "origin/main")
    before = origin_refs(repo)
    result = start(repo.path)
    assert (result.action, result.pre_sha) == ("rebased", own)
    assert result.post_sha == repo.git("rev-parse", "HEAD") != own
    assert is_ancestor(repo, tip)
    assert (repo.path / "own.txt").exists()
    assert "add own.txt" in repo.git("log", "--format=%s", "origin/main..HEAD")
    assert origin_refs(repo) == before


def test_start_merges_origin_main_into_a_published_branch_without_pushing(behind_main):
    repo = behind_main
    repo.git("push", "-q", "-u", "origin", "feature/x")
    own = repo.commit("own.txt")
    tip = repo.git("rev-parse", "origin/main")
    before = origin_refs(repo)
    result = start(repo.path)
    assert (result.action, result.pre_sha) == ("merged", own)
    assert is_ancestor(repo, tip) and is_ancestor(repo, own)
    assert repo.git("rev-parse", "HEAD^1") == own
    assert origin_refs(repo) == before


def test_start_records_the_update_in_the_state_file(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    result = start(repo.path)
    assert json.loads(record_file(repo, repo.path).read_text()) == {
        "branch": "feature/x",
        "pre_sha": own,
        "action": "rebase",
        "base": "origin/main",
        "post_sha": result.post_sha,
    }


def test_start_passes_a_skip_through_and_changes_nothing(behind_main):
    repo = behind_main
    head = repo.git("rev-parse", "HEAD")
    result = start(repo.path, skip_reason="json")
    assert (result.action, result.reason) == ("skip", "json")
    assert repo.git("rev-parse", "HEAD") == head
    assert not record_file(repo, repo.path).exists()


def test_start_passes_stop_dirty_through_and_changes_nothing(behind_main):
    repo = behind_main
    (repo.path / "README.md").write_text("changed\n")
    head = repo.git("rev-parse", "HEAD")
    result = start(repo.path)
    assert (result.action, result.files) == ("stop-dirty", ("README.md",))
    assert repo.git("rev-parse", "HEAD") == head
    assert repo.git("diff", "--name-only") == "README.md"
    assert not record_file(repo, repo.path).exists()


def test_start_fetches_the_default_branch_before_updating(repo):
    repo.commit("own.txt")
    other = repo.path.parent / "other"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(other)], check=True)
    (other / "landed.txt").write_text("x\n")
    repo.git("add", "landed.txt", cwd=other)
    repo.git("commit", "-q", "-m", "landed", cwd=other)
    repo.git("push", "-q", "origin", "main", cwd=other)
    landed = repo.git("rev-parse", "HEAD", cwd=other)
    assert start(repo.path).action == "rebased"
    assert is_ancestor(repo, landed)


def test_start_on_a_branch_that_already_has_origin_main_is_up_to_date(repo):
    own = repo.commit("own.txt")
    result = start(repo.path)
    assert result.action == "up-to-date"
    assert repo.git("rev-parse", "HEAD") == own
    assert not record_file(repo, repo.path).exists()


def test_start_fast_forwards_a_branch_with_no_commits_of_its_own(behind_main):
    repo = behind_main
    result = start(repo.path)
    assert result.action == "rebased"
    assert repo.git("rev-parse", "HEAD") == repo.git("rev-parse", "origin/main")


@pytest.mark.parametrize(
    ("published", "action", "in_progress"),
    [(False, "rebase", "rebase_in_progress"), (True, "merge", "merge_in_progress")],
    ids=["rebase", "merge"],
)
def test_start_reports_a_conflict_with_files_and_leaves_it_in_progress(
    repo, published, action, in_progress
):
    own = conflicting_edits(repo, published)
    refs = origin_refs(repo)
    result = start(repo.path)
    assert (result.action, result.files, result.pre_sha) == (
        "conflict",
        ("f.txt",),
        own,
    )
    assert result.post_sha is None
    assert origin_refs(repo) == refs
    assert getattr(probe(repo.path), in_progress)
    assert json.loads(record_file(repo, repo.path).read_text()) == {
        "branch": "feature/x",
        "pre_sha": own,
        "action": action,
        "base": "origin/main",
    }


def test_start_sees_a_conflict_outside_the_cwd_when_diff_relative_is_set(repo):
    conflicting_edits(repo)
    (repo.path / "sub").mkdir()
    repo.git("config", "diff.relative", "true")
    result = start(repo.path / "sub")
    assert (result.action, result.files) == ("conflict", ("f.txt",))


def test_start_reports_a_failed_update_without_unmerged_paths_as_an_error(
    behind_main,
):
    repo = behind_main
    repo.commit("own.txt")
    hook = repo.path / ".git" / "hooks" / "pre-rebase"
    hook.write_text("#!/bin/sh\necho hook refuses >&2\nexit 1\n")
    hook.chmod(0o755)
    result = start(repo.path)
    assert result.action == "error"
    assert result.exit_code == 1
    assert "hook refuses" in result.error
    assert result.files == ()


def refusing_hook(repo, name: str) -> None:
    hook = repo.path / ".git" / "hooks" / name
    hook.write_text("#!/bin/sh\necho hook refuses >&2\nexit 1\n")
    hook.chmod(0o755)


def test_a_refused_update_leaves_no_record_so_the_next_run_retries(behind_main):
    repo = behind_main
    repo.commit("own.txt")
    refusing_hook(repo, "pre-rebase")
    assert start(repo.path).action == "error"
    assert not record_file(repo, repo.path).exists()
    assert start(repo.path).action == "error"


def test_a_refused_merge_commit_keeps_the_record_so_abort_can_undo_it(behind_main):
    repo = behind_main
    repo.git("push", "-q", "-u", "origin", "feature/x")
    own = repo.commit("own.txt")
    refusing_hook(repo, "pre-merge-commit")
    assert start(repo.path).action == "error"
    assert probe(repo.path).merge_in_progress
    assert record_file(repo, repo.path).exists()
    result = sync_base.abort(repo.path)
    assert (result.action, result.pre_sha) == ("aborted", own)
    assert not probe(repo.path).merge_in_progress
    assert repo.git("status", "--porcelain") == ""


@pytest.mark.parametrize(
    "move",
    ["commit -q --allow-empty -m concurrent", "switch -q -c other"],
    ids=["head-moved", "branch-switched"],
)
def test_start_refuses_when_the_branch_moves_while_fetching(behind_main, move):
    repo = behind_main
    repo.commit("own.txt")
    during_fetch(repo, f'env -u GIT_DIR git -C "{repo.path}" {move}')
    result = start(repo.path)
    assert result.action == "error"
    assert "changed while fetching" in result.error
    assert not record_file(repo, repo.path).exists()
    assert not is_ancestor(repo, "origin/main")


def test_start_fetch_failure_names_the_remote_and_leaves_the_branch_alone(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    repo.git("remote", "set-url", "origin", str(repo.path.parent / "no-such-origin"))
    result = start(repo.path)
    assert (result.action, result.remote) == ("fetch-failed", "origin")
    assert "no-such-origin" in result.error
    assert repo.git("rev-parse", "HEAD") == own
    assert not record_file(repo, repo.path).exists()


def test_start_gives_up_on_a_fetch_that_hangs(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    during_fetch(repo, "exec sleep 5")
    result = start(repo.path, fetch_timeout=0.5)
    assert (result.action, result.remote) == ("fetch-failed", "origin")
    assert result.error == "timed out after 0.5 seconds"
    assert repo.git("rev-parse", "HEAD") == own
    assert not record_file(repo, repo.path).exists()


def test_start_fetches_with_terminal_prompts_disabled(behind_main, monkeypatch):
    repo = behind_main
    seen = repo.path.parent / "terminal-prompt.txt"
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    during_fetch(repo, f'printf %s "$GIT_TERMINAL_PROMPT" > "{seen}"')
    assert start(repo.path).action == "rebased"
    assert seen.read_text() == "0"


def test_start_again_during_a_conflict_reports_in_progress_and_keeps_the_state(repo):
    own = conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    saved = record_file(repo, repo.path).read_text()
    again = start(repo.path)
    assert again.action == "in-progress"
    assert "sync_base.py continue" in again.guidance
    assert record_file(repo, repo.path).read_text() == saved
    assert json.loads(saved)["pre_sha"] == own


@pytest.mark.parametrize(
    ("published", "verb"),
    [(False, "rebase"), (True, "merge")],
    ids=["rebase", "merge"],
)
def test_start_after_a_hand_abort_points_to_abort_which_clears_the_record(
    repo, published, verb
):
    own = conflicting_edits(repo, published)
    assert start(repo.path).action == "conflict"
    repo.git(verb, "--abort")
    again = start(repo.path)
    assert (again.action, again.reason) == ("in-progress", "unfinished update")
    assert "sync_base.py abort" in again.guidance
    assert "sync_base.py continue" not in again.guidance
    aborted = sync_base.abort(repo.path)
    assert (aborted.action, aborted.pre_sha) == ("aborted", own)
    assert start(repo.path).action == "conflict"


# A ref name cannot hold a space, so the second name is the closest legal form
# of a ``--upload-pack=<command>`` option.
@pytest.mark.parametrize("name", ["-x", "--upload-pack=touch-pwned"])
def test_default_branch_name_starting_with_a_dash_is_not_used_as_a_fetch_argument(
    repo, name
):
    head = repo.git("rev-parse", "HEAD")
    repo.git("update-ref", f"refs/remotes/origin/{name}", head)
    repo.git("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{name}")
    result = start(repo.path)
    assert (result.action, result.reason) == ("skip", "unsafe default branch name")
    assert repo.git("rev-parse", "HEAD") == head
    assert not record_file(repo, repo.path).exists()


def test_start_reports_the_update_error_when_unmerged_paths_cannot_be_listed(
    behind_main,
):
    repo = behind_main
    repo.commit("own.txt")
    hook = repo.path / ".git" / "hooks" / "pre-rebase"
    # The hook refuses the rebase and leaves the clone without a work tree, so the
    # follow-up ``git diff`` for unmerged paths fails too.
    hook.write_text(
        "#!/bin/sh\ngit config core.bare true\necho hook refuses >&2\nexit 1\n"
    )
    hook.chmod(0o755)
    try:
        result = start(repo.path)
    finally:
        repo.git("config", "core.bare", "false")
    assert result.action == "error"
    assert "hook refuses" in result.error
    assert result.files == ()
