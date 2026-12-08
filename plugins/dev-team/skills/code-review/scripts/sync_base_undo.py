"""Close out an update: ``finish`` drops the record, ``abort`` undoes the update.

``abort`` acts on the record only when it names the current branch, and never
resets the default branch. ``finish`` refuses while an update is in progress.
"""

from __future__ import annotations

import re
from pathlib import Path

import sync_base_git as git_ops
import sync_base_probe as branch_probe
from sync_base_decide import RESUME_GUIDANCE, SyncRecord, SyncResult

COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def finish(cwd: Path | None = None) -> SyncResult:
    """Drop the update record once the caller verified the update (tests, lint).

    Refuses while a rebase or merge is still in progress: the record is what
    ``abort`` needs to undo it.
    """
    cwd = git_ops.repo_root(cwd)
    kind = git_ops._in_progress_kind(cwd)
    if kind is not None:
        return SyncResult("in-progress", kind, guidance=RESUME_GUIDANCE)
    return SyncResult("finished" if git_ops.clear_record(cwd) else "nothing-to-finish")


def _restored(cwd: Path | None, pre_sha: str | None) -> bool:
    """HEAD is the pre-update commit (when known) and no tracked file is dirty."""
    return (
        pre_sha is None or git_ops._head(cwd) == pre_sha
    ) and not git_ops._dirty_files(cwd)


def _confirm_abort(
    cwd: Path | None, pre_sha: str | None, discarded: tuple[str, ...] = ()
) -> SyncResult:
    """Confirm the pre-update state is back, then drop the record."""
    if not _restored(cwd, pre_sha):
        return SyncResult(
            "error",
            error="HEAD or the working tree differs from the pre-update state",
            pre_sha=pre_sha,
        )
    git_ops.clear_record(cwd)
    return SyncResult("aborted", pre_sha=pre_sha, discarded_files=discarded)


def _stale_record_result(record: SyncRecord, reason: str = "") -> SyncResult:
    """The refusal to act on ``record``; by default because the branch left it."""
    expected = record.post_sha or record.pre_sha
    return SyncResult(
        "stale-state",
        reason or f"branch or HEAD moved since the update recorded {expected}",
        pre_sha=record.pre_sha,
        post_sha=record.post_sha,
    )


def _abort_never_completed(cwd: Path | None, record: SyncRecord) -> SyncResult:
    """The update never moved HEAD, so there is nothing to reset: drop the record."""
    branch = git_ops._current_branch(cwd, False)
    if not record.never_completed_at(branch, git_ops._head(cwd)):
        return _stale_record_result(record)
    git_ops.clear_record(cwd)
    return SyncResult("aborted", pre_sha=record.pre_sha)


def _abort_completed(cwd: Path | None, record: SyncRecord) -> SyncResult:
    """Reset a completed update, only while the branch still sits where it left it.

    ``pre_sha`` must look like a commit id: it becomes a git argument. A record
    naming the default branch is not one ``start`` wrote, so it is refused. So
    is any record while no remote default names that branch.
    """
    state = branch_probe.probe(cwd, look_up_pr=False)
    if state.default_name is None or record.branch == state.default_name:
        return _stale_record_result(
            record, "the update record may name the default branch"
        )
    if not COMMIT_ID.fullmatch(record.pre_sha or "") or not record.completed_at(
        state.branch, state.head_sha
    ):
        return _stale_record_result(record)
    discarded, _ = git_ops._changed_tracked(cwd)
    done = git_ops._git(cwd, "reset", "--hard", record.pre_sha)
    if done.returncode != 0:
        return git_ops._git_error_result(done, record.pre_sha)
    return _confirm_abort(cwd, record.pre_sha, discarded)


def _abort_recorded(cwd: Path | None, record: SyncRecord) -> SyncResult:
    """Undo an update that is no longer in progress."""
    if record.post_sha is None:
        return _abort_never_completed(cwd, record)
    return _abort_completed(cwd, record)


def abort(cwd: Path | None = None) -> SyncResult:
    """Restore the branch to its pre-update commit and tree, then drop the record.

    In progress: the native abort. Completed: ``reset --hard <pre_sha>``, only
    when the branch and HEAD are still where the update left them; otherwise
    ``stale-state`` and nothing changes.
    """
    cwd = git_ops.repo_root(cwd)
    kind = git_ops._in_progress_kind(cwd)
    record = git_ops._read_record(cwd)
    if kind is None:
        return (
            SyncResult("nothing-to-abort")
            if record is None
            else _abort_recorded(cwd, record)
        )
    # An update this tool did not start is left to its owner.
    own = git_ops._own_record(cwd)
    if own is None:
        if record is None:
            return SyncResult(
                "nothing-to-abort",
                f"a {kind} is in progress that sync_base did not start",
            )
        return SyncResult(
            "stale-state",
            f"the update record belongs to another branch than the {kind} in progress",
        )
    pre_sha = own.pre_sha
    done = git_ops._git(cwd, kind, "--abort")
    if done.returncode != 0:
        return git_ops._git_error_result(done, pre_sha)
    return _confirm_abort(cwd, pre_sha)
