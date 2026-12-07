#!/usr/bin/env python3
"""Decide how /code-review brings a branch up to date with origin/<default>.

``decide`` is pure: it maps a snapshot of branch state to one action and runs
no git. The caller (the skill) maps its flags to ``skip_reason`` and
``since_ref``, so this module holds no flag vocabulary. Actions:
``skip | stop-dirty | in-progress | stale-state | rebase | merge``.

A local-only branch is rebased; a published branch (upstream, ``origin/<branch>``,
open PR, or a PR lookup that errored) gets the base merged in, so nothing is
ever force-pushed. No push or stash is ever requested.

``start`` runs the update: it fetches, then rebases or merges, recording the
branch, pre-update SHA and (once clean) post-update SHA in a state file. Results:
``rebased | merged | up-to-date | conflict | error | fetch-failed``, or a
non-update decision passed through untouched.

``continue_update`` finishes a resolved rebase or merge (or reports the next
conflicting commit), ``finish`` drops the state file once the caller verified
the result, and ``abort`` restores the pre-update commit from any state: native
abort while a rebase or merge is in progress, ``reset --hard`` for a completed
update. They act on the state file only when it names the current branch;
``finish`` refuses while an update is in progress. Results: ``rebased |
merged | conflict | unresolved | error | nothing-to-continue``, ``finished |
in-progress | nothing-to-finish``, ``aborted | stale-state | nothing-to-abort``.

``probe`` is the I/O boundary: it reads that snapshot from git and ``gh``.
Every command is an argv list, never a shell string. The default base comes
only from ``review_gate_hash.default_base_ref()``, so the update base and the
review gate base cannot disagree.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# skills/code-review/scripts -> skills/code-review -> skills -> plugin root
# -> hooks/lib
_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

from git_safe_diff import run_safe_git_diff  # type: ignore[import-not-found]
from review_gate_hash import default_base_ref  # type: ignore[import-not-found]

REMOTE = "origin"
REMOTE_PREFIX = f"{REMOTE}/"
HEADS_PREFIX = "refs/heads/"
STATE_FILE = "code-review-sync.json"

GH_TIMEOUT_SECONDS = 30

# Listed as a dirty file when ``git diff`` fails, so the tree never reads clean.
DIFF_FAILED = "(git diff failed)"

# A conflict marker at a line start: git writes ``<<<<<<< <ours>``, a bare
# ``=======`` and ``>>>>>>> <theirs>``, plus ``||||||| <base>`` under diff3.
CONFLICT_MARKER = re.compile(r"^(?:<{7}|={7}|>{7}|\|{7})(?:[ \r]|$)", re.MULTILINE)
COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

# What a finished update reports, keyed by the update that ran.
OUTCOME = {"rebase": "rebased", "merge": "merged"}

CONTINUE_CMD = "sync_base.py continue"
ABORT_CMD = "sync_base.py abort"


@dataclass(frozen=True)
class SyncRecord:
    """The persisted record of an update that has started."""

    branch: str
    post_sha: str | None = None
    pre_sha: str | None = None
    resolved: tuple[str, ...] = ()

    def matches(self, branch: str | None, head_sha: str | None) -> bool:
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
        which = "rebase"
    elif state.merge_in_progress:
        which = "merge"
    elif state.record is not None and state.record.matches(
        state.branch, state.head_sha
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
    record = state.record
    if record is None or record.matches(state.branch, state.head_sha):
        return None
    return Decision("stale-state", "state file does not match this branch or HEAD")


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


def _git(cwd: Path | None, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def _git_bytes(cwd: Path | None, *args: str) -> subprocess.CompletedProcess[bytes]:
    """Run git without decoding its output, for content that may not be text."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=False)


def _git_out(cwd: Path | None, *args: str) -> str | None:
    done = _git(cwd, *args)
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def _head(cwd: Path | None) -> str | None:
    return _git_out(cwd, "rev-parse", "--verify", "-q", "HEAD")


def _nul_names(stdout: str) -> list[str]:
    """The names in NUL-separated git output, without the empty trailing entry."""
    return [name for name in stdout.split("\0") if name]


def _changed_tracked(cwd: Path | None) -> tuple[tuple[str, ...], bool]:
    """Tracked files with staged or unstaged changes, sorted, and whether any
    ``git diff`` failed."""
    names: set[str] = set()
    failed = False
    for target in ("--cached", None):
        done = run_safe_git_diff(["--name-only", "-z"], cwd, text=True, target=target)
        failed = failed or done.returncode != 0
        names.update(_nul_names(done.stdout))
    return tuple(sorted(names)), failed


def _dirty_files(cwd: Path | None) -> tuple[str, ...]:
    """Tracked files with staged or unstaged changes; untracked files are not dirty.

    A failing ``git diff`` adds ``DIFF_FAILED`` so the tree is never read as clean.
    """
    names, failed = _changed_tracked(cwd)
    return tuple(sorted({*names, DIFF_FAILED})) if failed else names


def _has_upstream(cwd: Path | None, branch: str) -> bool:
    """True when the upstream names this branch on a real remote.

    A branch cut from ``origin/main`` tracks it but was never pushed, so a
    merge ref naming another branch, or a ``.`` (local) remote, does not count.
    """
    remote = _git_out(cwd, "config", "--get", f"branch.{branch}.remote")
    merge = _git_out(cwd, "config", "--get", f"branch.{branch}.merge")
    return remote not in (None, ".") and merge == f"{HEADS_PREFIX}{branch}"


def _has_remote_branch(cwd: Path | None, branch: str) -> bool:
    ref = f"refs/remotes/{REMOTE_PREFIX}{branch}"
    return _git_out(cwd, "rev-parse", "--verify", "-q", ref) is not None


def _open_pr(cwd: Path | None, branch: str) -> bool | None:
    """True or False when ``gh`` answers; None when it is missing, fails or is unreadable."""
    try:
        done = subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--head",
                branch,
                "--state",
                "open",
                "--json",
                "number",
            ],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=GH_TIMEOUT_SECONDS,
        )
        if done.returncode != 0:
            return None
        prs = json.loads(done.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return bool(prs) if isinstance(prs, list) else None


def _git_path(cwd: Path | None, name: str) -> Path | None:
    """Resolve a path inside the git dir; correct in linked worktrees."""
    out = _git_out(cwd, "rev-parse", "--git-path", name)
    if out is None:
        return None
    path = Path(out)
    return path if path.is_absolute() else (cwd or Path.cwd()) / path


def _exists(cwd: Path | None, name: str) -> bool:
    path = _git_path(cwd, name)
    return path is not None and path.exists()


def _rebasing(cwd: Path | None) -> bool:
    return _exists(cwd, "rebase-merge") or _exists(cwd, "rebase-apply")


def _current_branch(cwd: Path | None, rebasing: bool) -> str | None:
    """The branch HEAD is on; during a rebase HEAD is detached, so read the
    branch being rebased from the rebase state instead."""
    branch = _git_out(cwd, "symbolic-ref", "--short", "-q", "HEAD")
    if branch is not None or not rebasing:
        return branch
    for name in ("rebase-merge/head-name", "rebase-apply/head-name"):
        path = _git_path(cwd, name)
        if path is not None and path.is_file():
            ref = path.read_text().strip()
            return (
                ref.removeprefix(HEADS_PREFIX) if ref.startswith(HEADS_PREFIX) else None
            )
    return None


def _state_path(cwd: Path | None) -> Path | None:
    return _git_path(cwd, STATE_FILE)


def _read_record(cwd: Path | None) -> SyncRecord | None:
    """The persisted sync record; an unreadable file reads as a record that
    matches nothing, so it surfaces as stale-state rather than vanishing."""
    path = _state_path(cwd)
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
        branch = data["branch"]
        post_sha, pre_sha = data.get("post_sha"), data.get("pre_sha")
        resolved = data.get("resolved", [])
        if (
            not isinstance(branch, str)
            or not all(isinstance(sha, str | None) for sha in (post_sha, pre_sha))
            or not isinstance(resolved, list)
            or not all(isinstance(path, str) for path in resolved)
        ):
            raise TypeError("state file fields have the wrong type")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return SyncRecord(branch="")
    return SyncRecord(branch, post_sha, pre_sha, tuple(resolved))


def _own_record(cwd: Path | None) -> SyncRecord | None:
    """The state record, only when it names the branch being updated; a record
    of another branch is not this update's and must not steer it."""
    record = _read_record(cwd)
    if record is None:
        return None
    return record if record.branch == _current_branch(cwd, _rebasing(cwd)) else None


def probe(cwd: Path | None = None) -> BranchState:
    """Read the branch state of the repository at ``cwd`` (default: the CWD)."""
    rebasing = _rebasing(cwd)
    branch = _current_branch(cwd, rebasing)
    pr = None if branch is None else _open_pr(cwd, branch)
    return BranchState(
        branch=branch,
        default_base=default_base_ref(cwd),
        head_sha=_head(cwd),
        dirty_files=_dirty_files(cwd),
        has_upstream=branch is not None and _has_upstream(cwd, branch),
        has_remote_branch=branch is not None and _has_remote_branch(cwd, branch),
        has_open_pr=pr is True,
        pr_lookup_failed=branch is not None and pr is None,
        rebase_in_progress=rebasing,
        merge_in_progress=_exists(cwd, "MERGE_HEAD"),
        record=_read_record(cwd),
    )


def _write_state(cwd: Path | None, **fields: str | None) -> None:
    path = _state_path(cwd)
    if path is not None:
        path.write_text(json.dumps(fields))


def clear_state(cwd: Path | None) -> bool:
    """Delete the state file; True when there was one to delete."""
    path = _state_path(cwd)
    if path is None or not path.is_file():
        return False
    path.unlink()
    return True


def _unmerged_files(cwd: Path | None) -> tuple[str, ...]:
    done = _git(cwd, "diff", "--name-only", "--diff-filter=U", "-z")
    return tuple(_nul_names(done.stdout))


def _git_failed(
    done: subprocess.CompletedProcess[str], pre_sha: str | None
) -> SyncResult:
    return SyncResult(
        "error",
        error=done.stderr.strip(),
        exit_code=done.returncode,
        pre_sha=pre_sha,
    )


def _failed_update(
    cwd: Path | None, done: subprocess.CompletedProcess[str], pre_sha: str | None
) -> SyncResult:
    """A rebase or merge step that exited non-zero: ``conflict`` when paths are
    unmerged, otherwise ``error``."""
    files = _unmerged_files(cwd)
    if files:
        return SyncResult("conflict", files=files, pre_sha=pre_sha)
    return _git_failed(done, pre_sha)


def _run_update(cwd: Path | None, state: BranchState, action: str) -> SyncResult:
    """Run the rebase or merge, recording the state first so ``abort`` can undo it."""
    base, pre_sha = state.default_base, state.head_sha
    record = {
        "branch": state.branch,
        "pre_sha": pre_sha,
        "action": action,
        "base": base,
    }
    _write_state(cwd, **record)
    verb = ("rebase",) if action == "rebase" else ("merge", "--no-edit")
    done = _git(cwd, *verb, "--end-of-options", base)
    if done.returncode != 0:
        return _failed_update(cwd, done, pre_sha)
    post_sha = _head(cwd)
    _write_state(cwd, **record, post_sha=post_sha)
    return SyncResult(OUTCOME[action], pre_sha=pre_sha, post_sha=post_sha)


def start(
    cwd: Path | None = None,
    skip_reason: str | None = None,
    since_ref: str | None = None,
) -> SyncResult:
    """Bring the branch up to date with ``origin/<default>``; never push or stash.

    A decision other than rebase or merge is passed through and git is left
    alone. The state file is written only when an update actually runs.
    """
    state = probe(cwd)
    decision = decide(state, skip_reason, since_ref)
    if decision.action not in ("rebase", "merge"):
        return SyncResult(**dataclasses.asdict(decision))
    fetched = _git(cwd, "fetch", "--end-of-options", REMOTE, state.default_name)
    if fetched.returncode != 0:
        return SyncResult("fetch-failed", remote=REMOTE, error=fetched.stderr.strip())
    if (
        _git(cwd, "merge-base", "--is-ancestor", state.default_base, "HEAD").returncode
        == 0
    ):
        return SyncResult("up-to-date", pre_sha=state.head_sha, post_sha=state.head_sha)
    return _run_update(cwd, state, decision.action)


def _in_progress(cwd: Path | None) -> str | None:
    """``"rebase"``, ``"merge"`` or None."""
    if _rebasing(cwd):
        return "rebase"
    return "merge" if _exists(cwd, "MERGE_HEAD") else None


class _SafetyCheckFailed(Exception):
    """A git command a safety check depends on exited non-zero."""

    def __init__(self, done: subprocess.CompletedProcess[str]) -> None:
        super().__init__(done.stderr)
        self.done = done


def _resolved_paths(cwd: Path | None) -> tuple[str, ...]:
    """Paths that were unmerged and have since been staged, relative to the
    repository root; git keeps them in the index as resolve-undo entries."""
    done = _git(cwd, "ls-files", "--resolve-undo", "--full-name", "-z")
    if done.returncode != 0:
        raise _SafetyCheckFailed(done)
    entries = (entry.partition("\t")[2] for entry in _nul_names(done.stdout))
    return tuple(sorted({path for path in entries if path}))


def _has_markers(text: str) -> bool:
    return CONFLICT_MARKER.search(text) is not None


def _files_with_markers(cwd: Path | None, paths: tuple[str, ...]) -> tuple[str, ...]:
    """Paths whose staged blob or working file still contains conflict markers."""
    toplevel = _git(cwd, "rev-parse", "--show-toplevel")
    if toplevel.returncode != 0 or not toplevel.stdout.strip():
        raise _SafetyCheckFailed(toplevel)
    top = Path(toplevel.stdout.strip())
    marked = []
    for path in paths:
        # Bytes, not text: a resolved binary file is not valid UTF-8.
        staged = _git_bytes(top, "show", f":{path}")
        try:
            working = (top / path).read_bytes().decode(errors="replace")
        except OSError:
            working = ""
        staged_text = staged.stdout.decode(errors="replace")
        if _has_markers(staged_text if staged.returncode == 0 else "") or (
            _has_markers(working)
        ):
            marked.append(path)
    return tuple(marked)


def _update_state(cwd: Path | None, **fields: str | list[str] | None) -> None:
    """Merge ``fields`` into an existing, readable state file; never create one."""
    path = _state_path(cwd)
    if path is None or not path.is_file():
        return
    try:
        data = json.loads(path.read_text())
        data.update(fields)
    except (OSError, ValueError, AttributeError):
        return
    path.write_text(json.dumps(data))


def _unresolved(cwd: Path | None, resolved: tuple[str, ...]) -> tuple[str, ...]:
    """Paths still unmerged, or staged as resolved but still holding markers."""
    return tuple(sorted({*_unmerged_files(cwd), *_files_with_markers(cwd, resolved)}))


def _continue_verb(kind: str) -> tuple[str, ...]:
    if kind == "rebase":
        return ("-c", "core.editor=true", "rebase", "--continue")
    return ("commit", "--no-edit")


def continue_update(cwd: Path | None = None) -> SyncResult:
    """Finish a rebase or merge whose conflicts the caller resolved and staged.

    Refuses while any path is unmerged or a resolved file still holds conflict
    markers; the update then stays in progress. A later commit of a rebase may
    conflict again, which is reported as ``conflict`` for the caller to loop on.
    """
    kind = _in_progress(cwd)
    if kind is None:
        return SyncResult("nothing-to-continue", "no rebase or merge in progress")
    try:
        resolved = _resolved_paths(cwd)
        unresolved = _unresolved(cwd, resolved)
    except _SafetyCheckFailed as failure:
        return _git_failed(failure.done, None)
    if unresolved:
        return SyncResult(
            "unresolved", "unmerged paths or conflict markers remain", files=unresolved
        )
    record = _own_record(cwd)
    pre_sha = record.pre_sha if record is not None else None
    earlier = record.resolved if record is not None else ()
    done = _git(cwd, *_continue_verb(kind))
    if done.returncode != 0:
        failed = _failed_update(cwd, done, pre_sha)
        if failed.action != "conflict":
            return failed
        if record is not None:
            _update_state(cwd, resolved=sorted({*earlier, *resolved}))
        return dataclasses.replace(failed, resolved_files=resolved)
    post_sha = _head(cwd)
    if record is not None:
        _update_state(cwd, post_sha=post_sha)
    return SyncResult(
        OUTCOME[kind],
        pre_sha=pre_sha,
        post_sha=post_sha,
        resolved_files=tuple(sorted({*earlier, *resolved})),
    )


def finish(cwd: Path | None = None) -> SyncResult:
    """Drop the state file once the caller verified the update (tests, lint).

    Refuses while a rebase or merge is still in progress: the state file is what
    ``abort`` needs to undo it.
    """
    kind = _in_progress(cwd)
    if kind is not None:
        return SyncResult(
            "in-progress",
            kind,
            guidance=f"Resume with {CONTINUE_CMD} or restore the branch with {ABORT_CMD}.",
        )
    return SyncResult("finished" if clear_state(cwd) else "nothing-to-finish")


def _restored(cwd: Path | None, pre_sha: str | None) -> bool:
    """HEAD is the pre-update commit (when known) and no tracked file is dirty."""
    return (pre_sha is None or _head(cwd) == pre_sha) and not _dirty_files(cwd)


def _aborted(
    cwd: Path | None, pre_sha: str | None, discarded: tuple[str, ...] = ()
) -> SyncResult:
    """Confirm the pre-update state is back, then drop the state file."""
    if not _restored(cwd, pre_sha):
        return SyncResult(
            "error",
            error="HEAD or the working tree differs from the pre-update state",
            pre_sha=pre_sha,
        )
    clear_state(cwd)
    return SyncResult("aborted", pre_sha=pre_sha, discarded_files=discarded)


def _abort_recorded(cwd: Path | None, record: SyncRecord) -> SyncResult:
    """Undo an update that is no longer in progress, if the branch still sits
    where the update left it."""
    # An update that never moved HEAD (it errored) has only its pre-update
    # commit to compare against.
    expected = record.post_sha or record.pre_sha
    resettable = record.post_sha is None or bool(
        COMMIT_ID.fullmatch(record.pre_sha or "")
    )
    if (
        expected is None
        or not resettable
        or _current_branch(cwd, False) != record.branch
        or _head(cwd) != expected
    ):
        return SyncResult(
            "stale-state",
            f"branch or HEAD moved since the update recorded {expected}",
            pre_sha=record.pre_sha,
            post_sha=record.post_sha,
        )
    if record.post_sha is None:
        clear_state(cwd)
        return SyncResult("aborted", pre_sha=record.pre_sha)
    discarded, _ = _changed_tracked(cwd)
    done = _git(cwd, "reset", "--hard", record.pre_sha)
    if done.returncode != 0:
        return _git_failed(done, record.pre_sha)
    return _aborted(cwd, record.pre_sha, discarded)


def abort(cwd: Path | None = None) -> SyncResult:
    """Restore the branch to its pre-update commit and tree, then drop the state.

    In progress: the native abort. Completed: ``reset --hard <pre_sha>``, only
    when the branch and HEAD are still where the update left them; otherwise
    ``stale-state`` and nothing changes.
    """
    kind = _in_progress(cwd)
    record = _read_record(cwd)
    if kind is None:
        return (
            SyncResult("nothing-to-abort")
            if record is None
            else _abort_recorded(cwd, record)
        )
    # An update this tool did not start is left to its owner.
    own = _own_record(cwd)
    if own is None:
        if record is None:
            return SyncResult(
                "nothing-to-abort",
                f"a {kind} is in progress that sync_base did not start",
            )
        return SyncResult(
            "stale-state",
            f"the state file belongs to another branch than the {kind} in progress",
        )
    pre_sha = own.pre_sha
    done = _git(cwd, kind, "--abort")
    if done.returncode != 0:
        return _git_failed(done, pre_sha)
    return _aborted(cwd, pre_sha)


LIFECYCLE: dict[str, Callable[[], SyncResult]] = {
    "continue": continue_update,
    "finish": finish,
    "abort": abort,
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("decide", "print the update action for the current branch as JSON"),
        (
            "start",
            "update the branch from origin/<default> and print the result as JSON",
        ),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--skip-reason", default=None)
        command.add_argument("--since", default=None)
    for name, help_text in (
        ("continue", "finish a resolved rebase or merge and print the result as JSON"),
        ("finish", "drop the state file after the update was verified"),
        ("abort", "restore the pre-update branch and print the result as JSON"),
    ):
        commands.add_parser(name, help=help_text)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "start":
        outcome = start(None, args.skip_reason, args.since)
    elif args.command == "decide":
        outcome = decide(probe(), args.skip_reason, args.since)
    else:
        outcome = LIFECYCLE[args.command]()
    print(json.dumps(dataclasses.asdict(outcome)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
