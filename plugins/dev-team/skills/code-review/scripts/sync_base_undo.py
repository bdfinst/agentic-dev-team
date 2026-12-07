"""Close out an update: ``finish`` drops the state, ``abort`` undoes the update.

``abort`` acts on the state file only when it names the current branch, and
``finish`` refuses while an update is in progress.
"""

from __future__ import annotations

import re
from pathlib import Path

import sync_base_git as g
from sync_base_decide import ABORT_CMD, CONTINUE_CMD, SyncRecord, SyncResult

COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def finish(cwd: Path | None = None) -> SyncResult:
    """Drop the state file once the caller verified the update (tests, lint).

    Refuses while a rebase or merge is still in progress: the state file is what
    ``abort`` needs to undo it.
    """
    kind = g._in_progress(cwd)
    if kind is not None:
        return SyncResult(
            "in-progress",
            kind,
            guidance=f"Resume with {CONTINUE_CMD} or restore the branch with {ABORT_CMD}.",
        )
    return SyncResult("finished" if g.clear_state(cwd) else "nothing-to-finish")


def _restored(cwd: Path | None, pre_sha: str | None) -> bool:
    """HEAD is the pre-update commit (when known) and no tracked file is dirty."""
    return (pre_sha is None or g._head(cwd) == pre_sha) and not g._dirty_files(cwd)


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
    g.clear_state(cwd)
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
        or g._current_branch(cwd, False) != record.branch
        or g._head(cwd) != expected
    ):
        return SyncResult(
            "stale-state",
            f"branch or HEAD moved since the update recorded {expected}",
            pre_sha=record.pre_sha,
            post_sha=record.post_sha,
        )
    if record.post_sha is None:
        g.clear_state(cwd)
        return SyncResult("aborted", pre_sha=record.pre_sha)
    discarded, _ = g._changed_tracked(cwd)
    done = g._git(cwd, "reset", "--hard", record.pre_sha)
    if done.returncode != 0:
        return g._git_failed(done, record.pre_sha)
    return _aborted(cwd, record.pre_sha, discarded)


def abort(cwd: Path | None = None) -> SyncResult:
    """Restore the branch to its pre-update commit and tree, then drop the state.

    In progress: the native abort. Completed: ``reset --hard <pre_sha>``, only
    when the branch and HEAD are still where the update left them; otherwise
    ``stale-state`` and nothing changes.
    """
    kind = g._in_progress(cwd)
    record = g._read_record(cwd)
    if kind is None:
        return (
            SyncResult("nothing-to-abort")
            if record is None
            else _abort_recorded(cwd, record)
        )
    # An update this tool did not start is left to its owner.
    own = g._own_record(cwd)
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
    done = g._git(cwd, kind, "--abort")
    if done.returncode != 0:
        return g._git_failed(done, pre_sha)
    return _aborted(cwd, pre_sha)
