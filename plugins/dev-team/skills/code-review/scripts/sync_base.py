#!/usr/bin/env python3
"""Decide how /code-review brings a branch up to date with origin/<default>.

``decide`` is pure: it maps a snapshot of branch state to one action and runs
no git. The caller (the skill) maps its flags to ``skip_reason`` and
``since_ref``, so this module holds no flag vocabulary. Actions:
``skip | stop-dirty | in-progress | stale-state | rebase | merge``.

A local-only branch is rebased; a published branch (upstream, ``origin/<branch>``,
open PR, or a PR lookup that errored) gets the base merged in, so nothing is
ever force-pushed. No push or stash is ever requested.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

REMOTE_PREFIX = "origin/"

CONTINUE_CMD = "sync_base.py continue"
ABORT_CMD = "sync_base.py abort"


@dataclass(frozen=True)
class SyncRecord:
    """The persisted record of an update that has started."""

    branch: str
    post_sha: str | None = None


@dataclass(frozen=True)
class BranchState:
    """Snapshot of the repository; ``branch`` is None when HEAD is detached."""

    branch: str | None = None
    default_base: str | None = None
    head_sha: str | None = None
    dirty_files: tuple[str, ...] = ()
    has_upstream: bool = False
    has_remote_branch: bool = False
    has_open_pr: bool = False
    pr_lookup_failed: bool = False
    rebase_in_progress: bool = False
    merge_in_progress: bool = False
    record: SyncRecord | None = None

    @property
    def detached(self) -> bool:
        return self.branch is None

    @property
    def published(self) -> bool:
        return (
            self.has_upstream
            or self.has_remote_branch
            or self.has_open_pr
            or self.pr_lookup_failed
        )

    @property
    def default_name(self) -> str | None:
        base = self.default_base
        if base is None or not base.startswith(REMOTE_PREFIX):
            return None
        return base[len(REMOTE_PREFIX) :]


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str = ""
    files: tuple[str, ...] = ()
    guidance: str = ""


def _skip(reason: str) -> Decision:
    return Decision("skip", reason)


def _rule_skip_reason(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    return _skip(skip_reason) if skip_reason else None


def _rule_since_scope(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    """``--since`` updates only when it names the default branch."""
    name = state.default_name
    if since_ref is None or name is None:
        return None
    if since_ref in (name, f"{REMOTE_PREFIX}{name}"):
        return None
    return _skip("since")


def _rule_detached(state: BranchState, skip_reason: str | None, since_ref: str | None):
    return _skip("detached HEAD") if state.detached else None


def _rule_no_remote_default(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    return _skip("no remote default") if state.default_name is None else None


def _rule_on_default_branch(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    return _skip("on default branch") if state.branch == state.default_name else None


def _rule_in_progress(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    if state.rebase_in_progress:
        which = "rebase"
    elif state.merge_in_progress:
        which = "merge"
    elif (
        state.record is not None
        and state.record.post_sha is not None
        and state.record.post_sha == state.head_sha
        and state.record.branch == state.branch
    ):
        which = "unverified update"
    else:
        return None
    return Decision(
        "in-progress",
        which,
        guidance=f"Resume with {CONTINUE_CMD} or restore the branch with {ABORT_CMD}.",
    )


def _rule_stale_state(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    return (
        Decision("stale-state", "state file does not match this branch or HEAD")
        if (state.record is not None)
        else None
    )


def _rule_dirty(state: BranchState, skip_reason: str | None, since_ref: str | None):
    if not state.dirty_files:
        return None
    return Decision("stop-dirty", "uncommitted changes", files=state.dirty_files)


def _rule_update(state: BranchState, skip_reason: str | None, since_ref: str | None):
    return Decision("merge" if state.published else "rebase")


# Order is the contract: skips run before the dirty check so a skipped mode
# never prompts; an interrupted update outranks the dirty check because it
# leaves the tree dirty by itself.
RULES: tuple[Callable[[BranchState, str | None, str | None], Decision | None], ...] = (
    _rule_skip_reason,
    _rule_since_scope,
    _rule_detached,
    _rule_no_remote_default,
    _rule_on_default_branch,
    _rule_in_progress,
    _rule_stale_state,
    _rule_dirty,
    _rule_update,
)


def decide(
    state: BranchState, skip_reason: str | None, since_ref: str | None
) -> Decision:
    for rule in RULES:
        decision = rule(state, skip_reason, since_ref)
        if decision is not None:
            return decision
    raise AssertionError("_rule_update always decides")
