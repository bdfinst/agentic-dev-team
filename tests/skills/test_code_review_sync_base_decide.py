"""decide() picks the base-sync action from a branch-state snapshot, and
resolve_since maps a ``--since`` ref to the gate's base. Pure: no git, no network.
"""

from __future__ import annotations

import pytest
from sync_base_helpers import HEAD, SyncRecord, clean_branch, decide, sync_base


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


@pytest.mark.parametrize(
    ("overrides", "which"),
    [
        ({"rebase_in_progress": True}, "rebase"),
        ({"merge_in_progress": True}, "merge"),
    ],
    ids=["rebase", "merge"],
)
def test_interrupted_update_names_what_and_how_to_continue_or_abort(overrides, which):
    decision = decide(clean_branch(**overrides), None, None)
    assert (decision.action, decision.reason) == ("in-progress", which)
    assert "sync_base.py continue" in decision.guidance
    assert "sync_base.py abort" in decision.guidance


def test_unverified_update_is_guided_to_finish_or_abort_never_to_continue():
    state = clean_branch(record=SyncRecord("feature/x", post_sha=HEAD))
    decision = decide(state, None, None)
    assert (decision.action, decision.reason) == ("in-progress", "unverified update")
    assert "sync_base.py finish" in decision.guidance
    assert "sync_base.py abort" in decision.guidance
    assert "sync_base.py continue" not in decision.guidance


def test_interrupted_update_outranks_the_dirty_check():
    state = clean_branch(rebase_in_progress=True, dirty_files=("src/a.py",))
    assert decide(state, None, None).action == "in-progress"


@pytest.mark.parametrize(
    "record",
    [
        SyncRecord("other-branch", post_sha=HEAD),
        SyncRecord("feature/x", post_sha="b" * 40),
        SyncRecord("feature/x", post_sha=None),
        SyncRecord("feature/x", pre_sha="b" * 40),
        SyncRecord("other-branch", pre_sha=HEAD),
    ],
    ids=[
        "other-branch",
        "head-moved",
        "no-shas",
        "never-completed-head-moved",
        "never-completed-other-branch",
    ],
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


def test_decide_reaches_each_of_its_six_actions_and_no_other():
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


@pytest.mark.parametrize(
    ("since_ref", "resolved"),
    [
        ("main", "origin/main"),
        ("origin/main", "origin/main"),
        ("abc1234", "abc1234"),
        ("feature/x", "feature/x"),
        (None, None),
    ],
)
def test_resolve_since_maps_only_the_default_branch_to_the_remote_base(
    since_ref, resolved
):
    assert sync_base.resolve_since(clean_branch(), since_ref) == resolved


def test_resolve_since_leaves_a_ref_alone_when_there_is_no_remote_default():
    state = clean_branch(default_base="main")
    assert sync_base.resolve_since(state, "main") == "main"


@pytest.mark.parametrize("name", ["-x", "--upload-pack=touch pwned"])
def test_default_branch_name_starting_with_a_dash_is_skipped_as_unsafe(name):
    decision = decide(clean_branch(default_base=f"origin/{name}"), None, None)
    assert (decision.action, decision.reason) == ("skip", "unsafe default branch name")
