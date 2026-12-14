"""The pure half of base sync: state types, the ordered rules and ``decide``.

No git, no network, no filesystem; ``sync_base`` documents the whole tool.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from dataclasses import dataclass

REMOTE = "origin"
REMOTE_PREFIX = f"{REMOTE}/"

# The two ways an update runs; each is also the git subcommand that runs it.
REBASE = "rebase"
MERGE = "merge"

CONTINUE_CMD = "sync_base.py continue"
ABORT_CMD = "sync_base.py abort"
FINISH_CMD = "sync_base.py finish"

# For a rebase or merge that is still running.
RESUME_GUIDANCE = f"Resume with {CONTINUE_CMD} or restore the branch with {ABORT_CMD}."
# For an update that completed but was never verified: there is nothing to continue.
UNVERIFIED_GUIDANCE = (
    f"Verify with the tests and lint, then run {FINISH_CMD}, "
    f"or restore the branch with {ABORT_CMD}."
)
# For an update that stopped without completing and is no longer running, such as
# after a hand-run ``git rebase --abort``: only the record is left.
UNFINISHED_GUIDANCE = f"Run {ABORT_CMD} to clear the update record, then re-run."


# The record's field for the update kind is persisted under another key.
_KIND_KEY = "action"


@dataclass(frozen=True)
class SyncRecord:
    """The persisted record of an update that has started. ``to_json`` and
    ``from_json`` are the only code that knows its stored shape."""

    branch: str
    post_sha: str | None = None
    pre_sha: str | None = None
    resolved_files: tuple[str, ...] = ()
    kind: str | None = None
    base: str | None = None

    def to_json(self) -> str:
        """The stored text; a field with no value is left out."""
        fields = dataclasses.asdict(self)
        fields[_KIND_KEY] = fields.pop("kind")
        return json.dumps({k: v for k, v in fields.items() if v not in (None, ())})

    @classmethod
    def from_json(cls, text: str) -> SyncRecord:
        """Read stored text; raises ``ValueError`` or ``TypeError`` otherwise."""
        data = json.loads(text)
        if not isinstance(data, dict):
            raise TypeError("the update record is not an object")
        branch = data.get("branch")
        optional = [data.get(k) for k in ("post_sha", "pre_sha", _KIND_KEY, "base")]
        resolved = data.get("resolved_files", [])
        if (
            not isinstance(branch, str)
            or not all(isinstance(value, str | None) for value in optional)
            or not isinstance(resolved, list)
            or not all(isinstance(name, str) for name in resolved)
        ):
            raise TypeError("update record fields have the wrong type")
        post_sha, pre_sha, kind, base = optional
        return cls(branch, post_sha, pre_sha, tuple(resolved), kind, base)

    def never_completed_at(self, branch: str | None, head_sha: str | None) -> bool:
        """True when an update of ``branch`` started at ``head_sha`` and left it there."""
        return (
            self.post_sha is None
            and self.pre_sha is not None
            and self.pre_sha == head_sha
            and self.branch == branch
        )

    def completed_at(self, branch: str | None, head_sha: str | None) -> bool:
        """True when this record describes an update completed on ``branch`` at ``head_sha``."""
        return (
            self.post_sha is not None
            and self.post_sha == head_sha
            and self.branch == branch
        )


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
        return base.removeprefix(REMOTE_PREFIX)


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str = ""
    files: tuple[str, ...] = ()
    guidance: str = ""


@dataclass(frozen=True)
class SyncResult(Decision):
    """What ``start`` did: ``action`` is a ``Decision`` action passed through
    (the git was left alone) or the outcome of running the update."""

    pre_sha: str | None = None
    post_sha: str | None = None
    remote: str | None = None
    error: str = ""
    exit_code: int | None = None
    resolved_files: tuple[str, ...] = ()
    discarded_files: tuple[str, ...] = ()


def _skip(reason: str) -> Decision:
    return Decision("skip", reason)


def _rule_skip_reason(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    return _skip(skip_reason) if skip_reason else None


def _names_default_branch(state: BranchState, since_ref: str | None) -> bool:
    name = state.default_name
    return name is not None and since_ref in (name, f"{REMOTE_PREFIX}{name}")


def resolve_since(state: BranchState, since_ref: str | None) -> str | None:
    """The ref a ``--since`` listing must diff against: ``origin/<default>`` when
    ``since_ref`` names the default branch, so a stale local branch is never
    used; any other ref is returned unchanged."""
    return state.default_base if _names_default_branch(state, since_ref) else since_ref


def _rule_since_scope(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    """``--since`` updates only when it names the default branch."""
    if since_ref is None or state.default_name is None:
        return None
    return None if _names_default_branch(state, since_ref) else _skip("since")


def _rule_detached(state: BranchState, skip_reason: str | None, since_ref: str | None):
    return _skip("detached HEAD") if state.detached else None


def _rule_no_remote_default(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    return _skip("no remote default") if state.default_name is None else None


def _rule_unsafe_default_name(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    """A name starting with ``-`` would be read by git as an option."""
    name = state.default_name
    return _skip("unsafe default branch name") if name and name[0] == "-" else None


def _rule_on_default_branch(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    return _skip("on default branch") if state.branch == state.default_name else None


def _rule_in_progress(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    if state.rebase_in_progress:
        return Decision("in-progress", REBASE, guidance=RESUME_GUIDANCE)
    if state.merge_in_progress:
        return Decision("in-progress", MERGE, guidance=RESUME_GUIDANCE)
    if state.record is not None and state.record.completed_at(
        state.branch, state.head_sha
    ):
        return Decision(
            "in-progress", "unverified update", guidance=UNVERIFIED_GUIDANCE
        )
    if state.record is not None and state.record.never_completed_at(
        state.branch, state.head_sha
    ):
        return Decision(
            "in-progress", "unfinished update", guidance=UNFINISHED_GUIDANCE
        )
    return None


def _rule_stale_state(
    state: BranchState, skip_reason: str | None, since_ref: str | None
):
    record = state.record
    if record is None or record.completed_at(state.branch, state.head_sha):
        return None
    return Decision(
        "stale-state", "the update record does not match this branch or HEAD"
    )


def _rule_dirty(state: BranchState, skip_reason: str | None, since_ref: str | None):
    if not state.dirty_files:
        return None
    return Decision("stop-dirty", "uncommitted changes", files=state.dirty_files)


def _rule_update(state: BranchState, skip_reason: str | None, since_ref: str | None):
    return Decision(MERGE if state.published else REBASE)


# Order is the contract: skips run before the dirty check so a skipped mode
# never prompts; an interrupted update outranks the dirty check because it
# leaves the tree dirty by itself.
RULES: tuple[Callable[[BranchState, str | None, str | None], Decision | None], ...] = (
    _rule_skip_reason,
    _rule_since_scope,
    _rule_detached,
    _rule_no_remote_default,
    _rule_unsafe_default_name,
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
