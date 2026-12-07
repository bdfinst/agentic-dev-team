"""decide() picks the base-sync action from a branch-state snapshot.

Pure-function tests: no git, no network. Probing real repositories and the CLI
are covered separately.
"""

from __future__ import annotations

import dataclasses
import sys

import pytest
from skill_doc_helpers import PLUGIN_ROOT

sys.path.insert(0, str(PLUGIN_ROOT / "skills" / "code-review" / "scripts"))
from sync_base import BranchState, SyncRecord, decide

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
        ("--since=abc12", "skip"),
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


def test_no_dirty_files_means_clean_even_when_untracked_files_exist():
    # Untracked files never reach BranchState.dirty_files, so a clean snapshot
    # updates.
    assert decide(clean_branch(dirty_files=()), None, None).action == "rebase"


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


def test_decide_is_pure_and_leaves_the_state_unchanged():
    state = clean_branch(dirty_files=("src/a.py",))
    before = dataclasses.asdict(state)
    decide(state, None, None)
    assert dataclasses.asdict(state) == before


def test_actions_never_include_push_or_stash():
    seen = {
        decide(clean_branch(**o), None, None).action
        for o in (
            {},
            {"has_upstream": True},
            {"dirty_files": ("a",)},
            {"rebase_in_progress": True},
            {"branch": None},
        )
    }
    assert not seen & {"push", "stash"}
