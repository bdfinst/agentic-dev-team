"""Git plumbing for base sync: running git, repository state, the update record.

Every command is an argv list, never a shell string. Each entry point runs
from ``repo_root``, because some git commands (``ls-files``) see only the
directory they run in. Other ``sync_base_*``
modules call these helpers through this module so a test can patch the seam.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# skills/code-review/scripts -> skills/code-review -> skills -> plugin root
# -> hooks/lib
_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

from git_safe_diff import run_safe_git_diff  # type: ignore[import-not-found]
from sync_base_decide import MERGE, REBASE, SyncRecord, SyncResult

HEADS_PREFIX = "refs/heads/"
RECORD_FILE = "code-review-sync.json"

# Listed as a dirty file when ``git diff`` fails, so the tree never reads clean.
DIFF_FAILED = "(git diff failed)"


def _git(cwd: Path | None, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def _git_fetch(
    cwd: Path | None, remote: str, branch: str, timeout: float
) -> subprocess.CompletedProcess[str]:
    """Fetch with git's own terminal prompts disabled (a helper such as ssh may
    still prompt); raises ``TimeoutExpired`` after ``timeout``."""
    return subprocess.run(
        ["git", "fetch", "--end-of-options", remote, branch],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def _git_bytes(cwd: Path | None, *args: str) -> subprocess.CompletedProcess[bytes]:
    """Run git without decoding its output, for content that may not be text."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=False)


def _git_out(cwd: Path | None, *args: str) -> str | None:
    done = _git(cwd, *args)
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def _git_failed(
    done: subprocess.CompletedProcess[str], pre_sha: str | None
) -> SyncResult:
    return SyncResult(
        "error",
        error=done.stderr.strip(),
        exit_code=done.returncode,
        pre_sha=pre_sha,
    )


def repo_root(cwd: Path | None) -> Path | None:
    """The top of the work tree holding ``cwd``; ``cwd`` itself outside one."""
    top = _git_out(cwd, "rev-parse", "--show-toplevel")
    return cwd if top is None else Path(top)


def _head(cwd: Path | None) -> str | None:
    return _git_out(cwd, "rev-parse", "--verify", "-q", "HEAD")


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


def _in_progress_kind(cwd: Path | None) -> str | None:
    """``REBASE``, ``MERGE`` or None."""
    if _rebasing(cwd):
        return REBASE
    return MERGE if _exists(cwd, "MERGE_HEAD") else None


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


def _record_path(cwd: Path | None) -> Path | None:
    return _git_path(cwd, RECORD_FILE)


def _read_record(cwd: Path | None) -> SyncRecord | None:
    """The persisted sync record; an unreadable file reads as a record that
    matches nothing, so it surfaces as stale-state rather than vanishing."""
    path = _record_path(cwd)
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
            raise TypeError("update record fields have the wrong type")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return SyncRecord(branch="")
    return SyncRecord(branch, post_sha, pre_sha, tuple(resolved))


def _own_record(cwd: Path | None) -> SyncRecord | None:
    """The persisted record, only when it names the branch being updated; a record
    of another branch is not this update's and must not steer it."""
    record = _read_record(cwd)
    if record is None:
        return None
    return record if record.branch == _current_branch(cwd, _rebasing(cwd)) else None


def _replace_text(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically: a reader sees the old or the new
    content, never a partial file."""
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.")
    try:
        with os.fdopen(handle, "w") as out:
            out.write(text)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def _write_record(cwd: Path | None, **fields: str | None) -> None:
    path = _record_path(cwd)
    if path is not None:
        _replace_text(path, json.dumps(fields))


def _update_record(cwd: Path | None, **fields: str | list[str] | None) -> None:
    """Merge ``fields`` into an existing, readable record file; never create one."""
    path = _record_path(cwd)
    if path is None or not path.is_file():
        return
    try:
        data = json.loads(path.read_text())
        data.update(fields)
    except (OSError, ValueError, AttributeError):
        return
    _replace_text(path, json.dumps(data))


def clear_record(cwd: Path | None) -> bool:
    """Delete the record file; True when there was one to delete."""
    path = _record_path(cwd)
    if path is None or not path.is_file():
        return False
    path.unlink()
    return True
