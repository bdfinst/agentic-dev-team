#!/usr/bin/env python3
"""Decide how /code-review brings a branch up to date with origin/<default>.

``decide`` is pure: it maps a snapshot of branch state to one action and runs
no git. The caller (the skill) maps its flags to ``skip_reason`` and
``since_ref``, so this module holds no flag vocabulary. Actions:
``skip | stop-dirty | in-progress | stale-state | rebase | merge``.

A local-only branch is rebased; a published branch (upstream, ``origin/<branch>``,
open PR, or a PR lookup that errored) gets the base merged in, so nothing is
ever force-pushed. No push or stash is ever requested.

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

REMOTE_PREFIX = "origin/"
HEADS_PREFIX = "refs/heads/"
STATE_FILE = "code-review-sync.json"

GH_TIMEOUT_SECONDS = 30

# Listed as a dirty file when ``git diff`` fails, so the tree never reads clean.
DIFF_FAILED = "(git diff failed)"

CONTINUE_CMD = "sync_base.py continue"
ABORT_CMD = "sync_base.py abort"


@dataclass(frozen=True)
class SyncRecord:
    """The persisted record of an update that has started."""

    branch: str
    post_sha: str | None = None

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


def _git_out(cwd: Path | None, *args: str) -> str | None:
    done = _git(cwd, *args)
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def _dirty_files(cwd: Path | None) -> tuple[str, ...]:
    """Tracked files with staged or unstaged changes; untracked files are not dirty.

    A failing ``git diff`` adds ``DIFF_FAILED`` so the tree is never read as clean.
    """
    names: set[str] = set()
    for target in ("--cached", None):
        done = run_safe_git_diff(["--name-only", "-z"], cwd, text=True, target=target)
        if done.returncode != 0:
            names.add(DIFF_FAILED)
        names.update(name for name in done.stdout.split("\0") if name)
    return tuple(sorted(names))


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


def _read_record(cwd: Path | None) -> SyncRecord | None:
    """The persisted sync record; an unreadable file reads as a record that
    matches nothing, so it surfaces as stale-state rather than vanishing."""
    path = _git_path(cwd, STATE_FILE)
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text())
        branch, post_sha = data["branch"], data.get("post_sha")
        if not isinstance(branch, str) or not isinstance(post_sha, str | None):
            raise TypeError("state file fields have the wrong type")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return SyncRecord(branch="")
    return SyncRecord(branch, post_sha)


def probe(cwd: Path | None = None) -> BranchState:
    """Read the branch state of the repository at ``cwd`` (default: the CWD)."""
    rebasing = _exists(cwd, "rebase-merge") or _exists(cwd, "rebase-apply")
    branch = _current_branch(cwd, rebasing)
    pr = None if branch is None else _open_pr(cwd, branch)
    return BranchState(
        branch=branch,
        default_base=default_base_ref(cwd),
        head_sha=_git_out(cwd, "rev-parse", "--verify", "-q", "HEAD"),
        dirty_files=_dirty_files(cwd),
        has_upstream=branch is not None and _has_upstream(cwd, branch),
        has_remote_branch=branch is not None and _has_remote_branch(cwd, branch),
        has_open_pr=pr is True,
        pr_lookup_failed=branch is not None and pr is None,
        rebase_in_progress=rebasing,
        merge_in_progress=_exists(cwd, "MERGE_HEAD"),
        record=_read_record(cwd),
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    decide_cmd = commands.add_parser(
        "decide", help="print the update action for the current branch as JSON"
    )
    decide_cmd.add_argument("--skip-reason", default=None)
    decide_cmd.add_argument("--since", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    decision = decide(probe(), args.skip_reason, args.since)
    print(json.dumps(dataclasses.asdict(decision)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
