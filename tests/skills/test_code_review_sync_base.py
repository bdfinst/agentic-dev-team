"""decide() picks the base-sync action from a branch-state snapshot; probe()
reads that snapshot from a real repository.

The decide tests are pure: no git, no network. The probe tests run real git in
temp repositories with a bare origin, and stub ``gh`` with a script on PATH.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import PLUGIN_ROOT

sys.path.insert(0, str(PLUGIN_ROOT / "skills" / "code-review" / "scripts"))
sys.path.insert(0, str(PLUGIN_ROOT / "hooks" / "lib"))
import sync_base
from review_gate_hash import default_base_ref
from sync_base import BranchState, SyncRecord, decide, probe, start

HEAD = "a" * 40


def clean_branch(**overrides) -> BranchState:
    """A feature branch behind origin/main: local-only unless overridden."""
    return dataclasses.replace(
        BranchState(branch="feature/x", default_base="origin/main", head_sha=HEAD),
        **overrides,
    )


def test_local_only_branch_is_rebased_without_files_or_guidance():
    decision = decide(clean_branch(), None, None)
    assert (decision.action, decision.files, decision.guidance) == ("rebase", (), "")


@pytest.mark.parametrize(
    "signal",
    [
        {"has_upstream": True},
        {"has_remote_branch": True},
        {"has_open_pr": True},
        {"pr_lookup_failed": True},
    ],
    ids=["upstream", "remote-branch", "open-pr", "pr-lookup-error"],
)
def test_published_branch_is_merged(signal):
    assert decide(clean_branch(**signal), None, None).action == "merge"


@pytest.mark.parametrize("reason", ["background", "json", "internal", "path", "all"])
def test_skip_reason_skips_and_is_echoed(reason):
    decision = decide(clean_branch(), reason, None)
    assert (decision.action, decision.reason) == ("skip", reason)


@pytest.mark.parametrize("reason", ["json", "background"])
def test_skip_wins_over_dirty_tree(reason):
    state = clean_branch(dirty_files=("src/a.py",))
    assert decide(state, reason, None).action == "skip"


@pytest.mark.parametrize(
    ("since_ref", "action"),
    [
        ("origin/main", "rebase"),
        ("main", "rebase"),
        ("abc1234", "skip"),
        ("feature/x", "skip"),
    ],
)
def test_since_updates_only_for_the_default_branch(since_ref, action):
    assert decide(clean_branch(), None, since_ref).action == action


def test_since_a_non_default_ref_skips_with_a_reason_naming_it():
    assert decide(clean_branch(), None, "abc1234").reason == "since"


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"branch": "main"}, "on default branch"),
        ({"branch": None}, "detached HEAD"),
        ({"default_base": None}, "no remote default"),
        ({"default_base": "main"}, "no remote default"),
    ],
    ids=["default-branch", "detached", "no-default-known", "local-only-default"],
)
def test_default_branch_detached_head_and_missing_remote_default_skip(
    overrides, reason
):
    decision = decide(clean_branch(**overrides), None, None)
    assert (decision.action, decision.reason) == ("skip", reason)


def test_default_branch_is_derived_from_the_resolved_base():
    state = clean_branch(branch="master", default_base="origin/master")
    assert decide(state, None, None).reason == "on default branch"


def test_dirty_tracked_files_stop_the_update_and_are_listed():
    files = ("src/a.py", "plans/p.md")
    decision = decide(clean_branch(dirty_files=files), None, None)
    assert (decision.action, decision.files) == ("stop-dirty", files)


@pytest.mark.parametrize(
    ("overrides", "which"),
    [
        ({"rebase_in_progress": True}, "rebase"),
        ({"merge_in_progress": True}, "merge"),
        ({"record": SyncRecord("feature/x", post_sha=HEAD)}, "unverified update"),
    ],
    ids=["rebase", "merge", "completed-unverified"],
)
def test_interrupted_update_names_what_and_how_to_continue_or_abort(overrides, which):
    decision = decide(clean_branch(**overrides), None, None)
    assert (decision.action, decision.reason) == ("in-progress", which)
    assert "sync_base.py continue" in decision.guidance
    assert "sync_base.py abort" in decision.guidance


def test_interrupted_update_outranks_the_dirty_check():
    state = clean_branch(rebase_in_progress=True, dirty_files=("src/a.py",))
    assert decide(state, None, None).action == "in-progress"


@pytest.mark.parametrize(
    "record",
    [
        SyncRecord("other-branch", post_sha=HEAD),
        SyncRecord("feature/x", post_sha="b" * 40),
        SyncRecord("feature/x", post_sha=None),
    ],
    ids=["other-branch", "head-moved", "no-post-sha"],
)
def test_state_file_that_no_longer_matches_is_stale(record):
    assert decide(clean_branch(record=record), None, None).action == "stale-state"


def test_stale_state_is_ignored_when_the_update_is_skipped():
    state = clean_branch(record=SyncRecord("other-branch", post_sha=HEAD))
    assert decide(state, "json", None).action == "skip"


STALE = SyncRecord("other-branch", post_sha=HEAD)


@pytest.mark.parametrize(
    ("overrides", "skip_reason", "since_ref", "action"),
    [
        ({"rebase_in_progress": True}, "json", None, "skip"),
        ({"merge_in_progress": True}, "json", None, "skip"),
        ({"merge_in_progress": True}, None, "abc1234", "skip"),
        ({"branch": None, "rebase_in_progress": True}, None, None, "skip"),
        ({"branch": "main", "merge_in_progress": True}, None, None, "skip"),
        ({"record": STALE, "dirty_files": ("a",)}, None, None, "stale-state"),
    ],
    ids=[
        "skip-reason-over-rebase",
        "skip-reason-over-merge",
        "since-over-merge",
        "detached-over-rebase",
        "default-branch-over-merge",
        "stale-state-over-dirty",
    ],
)
def test_earlier_rule_wins_over_a_later_one(overrides, skip_reason, since_ref, action):
    state = clean_branch(**overrides)
    assert decide(state, skip_reason, since_ref).action == action


def test_every_rule_outcome_is_an_allowed_action_and_none_is_push_or_stash():
    scenarios = [
        (clean_branch(), "json"),
        (clean_branch(dirty_files=("a",)), None),
        (clean_branch(rebase_in_progress=True), None),
        (clean_branch(record=STALE), None),
        (clean_branch(), None),
        (clean_branch(has_upstream=True), None),
    ]
    seen = {decide(state, skip, None).action for state, skip in scenarios}
    assert seen == {
        "skip",
        "stop-dirty",
        "in-progress",
        "stale-state",
        "rebase",
        "merge",
    }


class Repo:
    """A working clone with a bare ``origin``; ``git()`` runs in the clone."""

    def __init__(self, root: Path) -> None:
        self.origin = root / "origin.git"
        self.path = root / "work"

    def git(self, *args: str, cwd: Path | None = None) -> str:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd or self.path,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def commit(self, name: str, text: str = "x\n") -> str:
        (self.path / name).parent.mkdir(parents=True, exist_ok=True)
        (self.path / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", f"add {name}")
        return self.git("rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def hermetic_git(monkeypatch):
    for key, value in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }.items():
        monkeypatch.setenv(key, value)


class GhStub:
    """A ``gh`` script on PATH whose ``pr list`` answer the test chooses."""

    SCRIPT = """#!/bin/sh
printf '%s\\n' "$@" > "$GH_STUB_ARGS"
case "$GH_STUB_MODE" in
  open) echo '[{"number":7}]' ;;
  none) echo '[]' ;;
  garbage) echo 'not json' ;;
  object) echo '{}' ;;
  hang) exec sleep 5 ;;
  *) echo 'gh: boom' >&2; exit 1 ;;
esac
"""

    def __init__(self, bin_dir: Path, monkeypatch) -> None:
        self.bin_dir = bin_dir
        self.args_file = bin_dir / "gh-args.txt"
        self.monkeypatch = monkeypatch
        gh = bin_dir / "gh"
        gh.write_text(self.SCRIPT)
        gh.chmod(0o755)
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("GH_STUB_ARGS", str(self.args_file))
        self.answer("none")

    def answer(self, mode: str) -> None:
        self.monkeypatch.setenv("GH_STUB_MODE", mode)

    @property
    def args(self) -> list[str]:
        return self.args_file.read_text().split()


@pytest.fixture(autouse=True)
def gh_stub(tmp_path_factory, monkeypatch) -> GhStub:
    return GhStub(tmp_path_factory.mktemp("bin"), monkeypatch)


def make_repo(root: Path, default: str = "main", set_head: bool = True) -> Repo:
    """A clone on ``default`` with one commit pushed to a bare origin."""
    repo = Repo(root)
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", default, str(repo.origin)], check=True
    )
    repo.path.mkdir()
    repo.git("init", "-q", "-b", default)
    repo.git("remote", "add", "origin", str(repo.origin))
    repo.commit("README.md")
    repo.git("push", "-q", "origin", default)
    repo.git("fetch", "-q", "origin")
    if set_head:
        repo.git("remote", "set-head", "origin", default)
    return repo


@pytest.fixture
def repo(tmp_path) -> Repo:
    made = make_repo(tmp_path)
    made.git("switch", "-q", "-c", "feature/x")
    return made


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


@pytest.mark.parametrize("mode", ["fail", "garbage"])
def test_probe_treats_a_failing_pr_lookup_as_published(repo, gh_stub, mode):
    gh_stub.answer(mode)
    state = probe(repo.path)
    assert (state.pr_lookup_failed, state.has_open_pr, state.published) == (
        True,
        False,
        True,
    )


def test_open_pr_is_unknown_when_gh_answers_valid_json_that_is_not_a_list(
    repo, gh_stub
):
    gh_stub.answer("object")
    assert sync_base._open_pr(repo.path, "feature/x") is None


def test_open_pr_is_unknown_when_gh_times_out(repo, gh_stub, monkeypatch):
    gh_stub.answer("hang")
    monkeypatch.setattr(sync_base, "GH_TIMEOUT_SECONDS", 0.2)
    assert sync_base._open_pr(repo.path, "feature/x") is None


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


def conflicting_branch(repo: Repo, update: str, linked: Path | None = None) -> Path:
    """Leave a feature branch mid-``update`` (rebase or merge) with a conflict.

    The branch lives in the clone, or in the linked worktree at ``linked``.
    Returns the directory the update ran in.
    """
    repo.commit("f.txt", "base\n")
    repo.git("push", "-q", "origin", "main")
    if linked is None:
        where = repo.path
        repo.git("switch", "-q", "-c", "feature/x", "main")
        repo.commit("f.txt", "feature\n")
        repo.git("switch", "-q", "main")
        repo.commit("f.txt", "main\n")
        repo.git("switch", "-q", "feature/x")
    else:
        where = linked
        repo.git("worktree", "add", "-q", "-b", "feature/y", str(linked), "main")
        (linked / "f.txt").write_text("feature\n")
        repo.git("commit", "-q", "-am", "feature edit", cwd=linked)
        repo.commit("f.txt", "main\n")
    done = subprocess.run(
        ["git", update, "main"], cwd=where, capture_output=True, check=False
    )
    assert done.returncode != 0
    return where


def state_file(repo: Repo, cwd: Path) -> Path:
    git_path = Path(
        repo.git("rev-parse", "--git-path", "code-review-sync.json", cwd=cwd)
    )
    return git_path if git_path.is_absolute() else cwd / git_path


def write_record(repo: Repo, cwd: Path, **fields: str) -> None:
    state_file(repo, cwd).write_text(json.dumps(fields))


@pytest.fixture
def conflict_repo(tmp_path) -> Repo:
    return make_repo(tmp_path)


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
    assert state.record == SyncRecord("feature/x", post_sha=head)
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


SCRIPT = PLUGIN_ROOT / "skills" / "code-review" / "scripts" / "sync_base.py"


def run_cli(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=repo.path,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def behind_main(repo) -> Repo:
    """``feature/x`` sits one commit behind ``origin/main``."""
    repo.git("switch", "-q", "main")
    repo.commit("landed.txt")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "feature/x")
    return repo


def test_cli_decide_skip_reason_prints_skip_and_changes_nothing(behind_main):
    repo = behind_main
    head, index = repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")
    done = run_cli(repo, "decide", "--skip-reason", "json")
    assert done.returncode == 0
    assert json.loads(done.stdout) == {
        "action": "skip",
        "reason": "json",
        "files": [],
        "guidance": "",
    }
    assert (repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")) == (head, index)


def test_cli_decide_on_a_clean_local_branch_behind_main_says_rebase(behind_main):
    done = run_cli(behind_main, "decide")
    assert done.returncode == 0
    assert json.loads(done.stdout)["action"] == "rebase"


def test_cli_decide_on_a_dirty_branch_lists_files_and_changes_nothing(behind_main):
    repo = behind_main
    (repo.path / "README.md").write_text("changed\n")
    repo.git("add", "README.md")
    head, index = repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")
    done = run_cli(repo, "decide")
    assert done.returncode == 0
    decision = json.loads(done.stdout)
    assert (decision["action"], decision["files"]) == ("stop-dirty", ["README.md"])
    assert (repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")) == (head, index)


def test_cli_decide_since_a_non_default_ref_skips(behind_main):
    done = run_cli(behind_main, "decide", "--since", "abc1234")
    assert json.loads(done.stdout)["action"] == "skip"


def test_cli_decide_on_a_published_branch_says_merge(behind_main):
    behind_main.git("push", "-q", "-u", "origin", "feature/x")
    assert json.loads(run_cli(behind_main, "decide").stdout)["action"] == "merge"


def origin_refs(repo: Repo) -> str:
    return repo.git("for-each-ref", cwd=repo.origin)


def is_ancestor(repo: Repo, older: str, newer: str = "HEAD") -> bool:
    done = subprocess.run(
        ["git", "merge-base", "--is-ancestor", older, newer],
        cwd=repo.path,
        check=False,
    )
    return done.returncode == 0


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
    assert json.loads(state_file(repo, repo.path).read_text()) == {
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
    assert not state_file(repo, repo.path).exists()


def test_start_passes_stop_dirty_through_and_changes_nothing(behind_main):
    repo = behind_main
    (repo.path / "README.md").write_text("changed\n")
    head = repo.git("rev-parse", "HEAD")
    result = start(repo.path)
    assert (result.action, result.files) == ("stop-dirty", ("README.md",))
    assert repo.git("rev-parse", "HEAD") == head
    assert repo.git("diff", "--name-only") == "README.md"
    assert not state_file(repo, repo.path).exists()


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
    assert not state_file(repo, repo.path).exists()


def test_start_fast_forwards_a_branch_with_no_commits_of_its_own(behind_main):
    repo = behind_main
    result = start(repo.path)
    assert result.action == "rebased"
    assert repo.git("rev-parse", "HEAD") == repo.git("rev-parse", "origin/main")


def conflicting_edits(repo: Repo, published: bool = False) -> str:
    """Leave ``feature/x`` and ``origin/main`` with conflicting edits to ``f.txt``.

    Returns the branch tip. The branch is checked out and no update has run.
    """
    repo.git("switch", "-q", "main")
    repo.commit("f.txt", "base\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-C", "feature/x")
    own = repo.commit("f.txt", "feature\n")
    if published:
        repo.git("push", "-q", "-u", "origin", "feature/x")
    repo.git("switch", "-q", "main")
    repo.commit("f.txt", "main\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "feature/x")
    return own


@pytest.mark.parametrize(
    ("published", "action", "in_progress"),
    [(False, "rebase", "rebase_in_progress"), (True, "merge", "merge_in_progress")],
    ids=["rebase", "merge"],
)
def test_start_reports_a_conflict_with_files_and_leaves_it_in_progress(
    repo, published, action, in_progress
):
    own = conflicting_edits(repo, published)
    result = start(repo.path)
    assert (result.action, result.files, result.pre_sha) == (
        "conflict",
        ("f.txt",),
        own,
    )
    assert result.post_sha is None
    assert getattr(probe(repo.path), in_progress)
    assert json.loads(state_file(repo, repo.path).read_text()) == {
        "branch": "feature/x",
        "pre_sha": own,
        "action": action,
        "base": "origin/main",
    }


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


def test_start_fetch_failure_names_the_remote_and_leaves_the_branch_alone(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    repo.git("remote", "set-url", "origin", str(repo.path.parent / "no-such-origin"))
    result = start(repo.path)
    assert (result.action, result.remote) == ("fetch-failed", "origin")
    assert "no-such-origin" in result.error
    assert repo.git("rev-parse", "HEAD") == own
    assert not state_file(repo, repo.path).exists()


def test_cli_start_prints_the_result_as_json(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    done = run_cli(repo, "start")
    assert done.returncode == 0
    printed = json.loads(done.stdout)
    assert (printed["action"], printed["pre_sha"]) == ("rebased", own)
    assert printed["post_sha"] == repo.git("rev-parse", "HEAD")


def test_cli_start_passes_skip_reason_and_since_to_the_decision(behind_main):
    repo = behind_main
    head = repo.git("rev-parse", "HEAD")
    skipped = json.loads(run_cli(repo, "start", "--skip-reason", "json").stdout)
    assert (skipped["action"], skipped["reason"]) == ("skip", "json")
    other = json.loads(run_cli(repo, "start", "--since", "abc1234").stdout)
    assert other["action"] == "skip"
    assert repo.git("rev-parse", "HEAD") == head


def test_start_again_during_a_conflict_reports_in_progress_and_keeps_the_state(repo):
    own = conflicting_edits(repo)
    assert start(repo.path).action == "conflict"
    saved = state_file(repo, repo.path).read_text()
    again = start(repo.path)
    assert again.action == "in-progress"
    assert "sync_base.py continue" in again.guidance
    assert state_file(repo, repo.path).read_text() == saved
    assert json.loads(saved)["pre_sha"] == own
