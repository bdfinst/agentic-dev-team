"""Run the update and finish it: ``start`` and ``continue_update``.

``start`` fetches, then rebases or merges, recording the branch and pre-update
SHA in an update record before git runs. ``continue_update`` finishes a resolved
rebase or merge, refusing while a path is unmerged or still holds markers.
"""

from __future__ import annotations

import dataclasses
import re
import subprocess
import sys
from pathlib import Path

# skills/code-review/scripts -> skills/code-review -> skills -> plugin root
# -> hooks/lib
_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

import sync_base_git as git_ops
import sync_base_probe as branch_probe
from git_safe_diff import run_safe_git_diff  # type: ignore[import-not-found]
from sync_base_decide import (
    MERGE,
    REBASE,
    REMOTE,
    BranchState,
    SyncRecord,
    SyncResult,
)

# A conflict marker at a line start: git writes ``<<<<<<< <ours>``,
# ``>>>>>>> <theirs>`` and, under diff3, ``||||||| <base>``. The bare ``=======``
# divider is not listed: alone it is ordinary text (a Markdown setext heading),
# and in a real conflict the other markers are already found.
CONFLICT_MARKER = re.compile(r"^(?:<{7}|>{7}|\|{7})(?:[ \r]|$)", re.MULTILINE)

FETCH_TIMEOUT_SECONDS = 120

# What a finished update reports, keyed by the update that ran.
OUTCOME = {REBASE: "rebased", MERGE: "merged"}


class _SafetyCheckFailed(Exception):
    """A git command a safety check depends on exited non-zero."""

    def __init__(self, done: subprocess.CompletedProcess[str]) -> None:
        super().__init__(done.stderr)
        self.done = done


def _unmerged_files(cwd: Path | None) -> tuple[str, ...]:
    done = run_safe_git_diff(
        ["--name-only", "--diff-filter=U", "-z"], cwd, text=True, target=None
    )
    if done.returncode != 0:
        raise _SafetyCheckFailed(done)
    return tuple(git_ops._nul_names(done.stdout))


def _update_failure_result(
    cwd: Path | None, done: subprocess.CompletedProcess[str], pre_sha: str | None
) -> SyncResult:
    """A rebase or merge step that exited non-zero: ``conflict`` when paths are
    unmerged, otherwise ``error``."""
    try:
        files = _unmerged_files(cwd)
    except _SafetyCheckFailed:
        return git_ops._git_error_result(done, pre_sha)
    if files:
        return SyncResult("conflict", files=files, pre_sha=pre_sha)
    return git_ops._git_error_result(done, pre_sha)


def _left_no_trace(cwd: Path | None, pre_sha: str | None) -> bool:
    """No rebase or merge is running and HEAD never moved: nothing to undo."""
    return git_ops._in_progress_kind(cwd) is None and git_ops._head(cwd) == pre_sha


def _run_update(cwd: Path | None, state: BranchState, kind: str) -> SyncResult:
    """Run the rebase or merge, writing the record first so ``abort`` can undo it."""
    base, pre_sha = state.default_base, state.head_sha
    record = SyncRecord(state.branch, pre_sha=pre_sha, kind=kind, base=base)
    git_ops._write_record(cwd, record)
    git_args = (REBASE,) if kind == REBASE else (MERGE, "--no-edit")
    done = git_ops._git(cwd, *git_args, "--end-of-options", base)
    if done.returncode != 0:
        failed = _update_failure_result(cwd, done, pre_sha)
        if failed.action == "error" and _left_no_trace(cwd, pre_sha):
            git_ops.clear_record(cwd)
        return failed
    post_sha = git_ops._head(cwd)
    git_ops._write_record(cwd, dataclasses.replace(record, post_sha=post_sha))
    return SyncResult(OUTCOME[kind], pre_sha=pre_sha, post_sha=post_sha)


def _fetch_error(cwd: Path | None, branch: str, timeout: float) -> str | None:
    """Fetch ``branch`` from the remote; None on success, else what went wrong."""
    try:
        fetched = git_ops._git_fetch(cwd, REMOTE, branch, timeout)
    except subprocess.TimeoutExpired:
        return f"timed out after {timeout:g} seconds"
    return None if fetched.returncode == 0 else fetched.stderr.strip()


def _moved_since_probe(cwd: Path | None, state: BranchState) -> bool:
    """The decision and the recorded ``pre_sha`` describe a branch that is gone."""
    now = (git_ops._current_branch(cwd, False), git_ops._head(cwd))
    return now != (state.branch, state.head_sha)


def start(
    cwd: Path | None = None,
    skip_reason: str | None = None,
    since_ref: str | None = None,
    fetch_timeout: float = FETCH_TIMEOUT_SECONDS,
) -> SyncResult:
    """Bring the branch up to date with ``origin/<default>``; never push or stash.

    A decision other than rebase or merge is passed through and git is left
    alone. The record is written only when an update actually runs.
    """
    cwd = git_ops.repo_root(cwd)
    state, decision = branch_probe.probe_and_decide(cwd, skip_reason, since_ref)
    if decision.action not in (REBASE, MERGE):
        return SyncResult(**dataclasses.asdict(decision))
    fetch_error = _fetch_error(cwd, state.default_name, fetch_timeout)
    if fetch_error is not None:
        return SyncResult("fetch-failed", remote=REMOTE, error=fetch_error)
    if _moved_since_probe(cwd, state):
        return SyncResult(
            "error",
            error="the branch or HEAD changed while fetching; nothing was updated",
        )
    if (
        git_ops._git(
            cwd, "merge-base", "--is-ancestor", state.default_base, "HEAD"
        ).returncode
        == 0
    ):
        return SyncResult("up-to-date", pre_sha=state.head_sha, post_sha=state.head_sha)
    return _run_update(cwd, state, decision.action)


def _staged_resolutions(cwd: Path | None) -> tuple[str, ...]:
    """Paths that were unmerged and have since been staged, relative to the
    repository root; git keeps them in the index as resolve-undo entries."""
    done = git_ops._git(cwd, "ls-files", "--resolve-undo", "--full-name", "-z")
    if done.returncode != 0:
        raise _SafetyCheckFailed(done)
    entries = (entry.partition("\t")[2] for entry in git_ops._nul_names(done.stdout))
    return tuple(sorted({path for path in entries if path}))


def _has_markers(text: str) -> bool:
    return CONFLICT_MARKER.search(text) is not None


def _files_with_markers(cwd: Path | None, paths: tuple[str, ...]) -> tuple[str, ...]:
    """Paths whose staged blob or working file still contains conflict markers."""
    top = cwd or Path.cwd()
    marked = []
    for path in paths:
        # Bytes, not text: a resolved binary file is not valid UTF-8.
        staged = git_ops._git_bytes(top, "show", f":{path}")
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


def _unresolved(cwd: Path | None, resolved: tuple[str, ...]) -> tuple[str, ...]:
    """Paths still unmerged, or staged as resolved but still holding markers."""
    return tuple(sorted({*_unmerged_files(cwd), *_files_with_markers(cwd, resolved)}))


def _continue_step(cwd: Path | None, kind: str) -> subprocess.CompletedProcess[str]:
    """Commit the resolution without opening an editor."""
    if kind == REBASE:
        # GIT_EDITOR outranks every editor setting, so it is the one to set.
        return git_ops._git(cwd, REBASE, "--continue", env={"GIT_EDITOR": "true"})
    return git_ops._git(cwd, "commit", "--no-edit")


def continue_update(cwd: Path | None = None) -> SyncResult:
    """Finish a rebase or merge whose conflicts the caller resolved and staged.

    Refuses while any path is unmerged or a resolved file still holds conflict
    markers; the update then stays in progress. A later commit of a rebase may
    conflict again, which is reported as ``conflict`` for the caller to loop on.
    """
    cwd = git_ops.repo_root(cwd)
    kind = git_ops._in_progress_kind(cwd)
    if kind is None:
        return SyncResult("nothing-to-continue", "no rebase or merge in progress")
    try:
        staged = _staged_resolutions(cwd)
        unresolved = _unresolved(cwd, staged)
    except _SafetyCheckFailed as failure:
        return git_ops._git_error_result(failure.done, None)
    if unresolved:
        return SyncResult(
            "unresolved", "unmerged paths or conflict markers remain", files=unresolved
        )
    record = git_ops._own_record(cwd)
    pre_sha = record.pre_sha if record is not None else None
    earlier = record.resolved_files if record is not None else ()
    resolved_files = tuple(sorted({*earlier, *staged}))
    done = _continue_step(cwd, kind)
    if done.returncode != 0:
        failed = _update_failure_result(cwd, done, pre_sha)
        if failed.action != "conflict":
            return failed
        if record is not None:
            git_ops._write_record(
                cwd, dataclasses.replace(record, resolved_files=resolved_files)
            )
        return dataclasses.replace(failed, resolved_files=staged)
    post_sha = git_ops._head(cwd)
    if record is not None:
        git_ops._write_record(cwd, dataclasses.replace(record, post_sha=post_sha))
    return SyncResult(
        OUTCOME[kind],
        pre_sha=pre_sha,
        post_sha=post_sha,
        resolved_files=resolved_files,
    )
