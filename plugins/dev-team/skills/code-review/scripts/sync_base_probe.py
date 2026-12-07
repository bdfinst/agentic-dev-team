"""The I/O boundary of base sync: read a ``BranchState`` from git and ``gh``.

The default base comes only from ``review_gate_hash.default_base_ref()``, so
the update base and the review gate base cannot disagree.
"""

from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

# skills/code-review/scripts -> skills/code-review -> skills -> plugin root
# -> hooks/lib
_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

import sync_base_git as git_ops
from review_gate_hash import default_base_ref  # type: ignore[import-not-found]
from sync_base_decide import (
    REBASE,
    REMOTE_PREFIX,
    BranchState,
    Decision,
    decide,
)

GH_TIMEOUT_SECONDS = 30


def _has_upstream(cwd: Path | None, branch: str) -> bool:
    """True when the upstream names this branch on a real remote.

    A branch cut from ``origin/main`` tracks it but was never pushed, so a
    merge ref naming another branch, or a ``.`` (local) remote, does not count.
    """
    remote = git_ops._git_out(cwd, "config", "--get", f"branch.{branch}.remote")
    merge = git_ops._git_out(cwd, "config", "--get", f"branch.{branch}.merge")
    return remote not in (None, ".") and merge == f"{git_ops.HEADS_PREFIX}{branch}"


def _has_remote_branch(cwd: Path | None, branch: str) -> bool:
    ref = f"refs/remotes/{REMOTE_PREFIX}{branch}"
    return git_ops._git_out(cwd, "rev-parse", "--verify", "-q", ref) is not None


def _lookup_open_pr(cwd: Path | None, branch: str, timeout: float) -> bool | None:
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
            timeout=timeout,
        )
        if done.returncode != 0:
            return None
        prs = json.loads(done.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return bool(prs) if isinstance(prs, list) else None


def _with_pr_signal(
    cwd: Path | None, state: BranchState, gh_timeout: float
) -> BranchState:
    """``state`` plus what ``gh`` says about an open pull request."""
    if state.branch is None:
        return state
    found = _lookup_open_pr(cwd, state.branch, gh_timeout)
    return dataclasses.replace(
        state, has_open_pr=found is True, pr_lookup_failed=found is None
    )


def probe(
    cwd: Path | None = None,
    gh_timeout: float = GH_TIMEOUT_SECONDS,
    look_up_pr: bool = True,
) -> BranchState:
    """Read the branch state of the repository at ``cwd`` (default: the CWD).

    ``gh_timeout`` bounds the pull-request lookup; a lookup that runs out reads
    as a failed lookup, which counts as published. ``look_up_pr=False`` leaves
    ``gh`` alone, for a caller whose answer cannot depend on a pull request."""
    cwd = git_ops.repo_root(cwd)
    rebasing = git_ops._rebasing(cwd)
    branch = git_ops._current_branch(cwd, rebasing)
    state = BranchState(
        branch=branch,
        default_base=default_base_ref(cwd),
        head_sha=git_ops._head(cwd),
        dirty_files=git_ops._dirty_files(cwd),
        has_upstream=branch is not None and _has_upstream(cwd, branch),
        has_remote_branch=branch is not None and _has_remote_branch(cwd, branch),
        rebase_in_progress=rebasing,
        merge_in_progress=git_ops._exists(cwd, "MERGE_HEAD"),
        record=git_ops._read_record(cwd),
    )
    return _with_pr_signal(cwd, state, gh_timeout) if look_up_pr else state


def probe_and_decide(
    cwd: Path | None, skip_reason: str | None, since_ref: str | None
) -> tuple[BranchState, Decision]:
    """Decide from local state, asking ``gh`` only when the answer is a rebase:
    an open pull request is the one thing that can turn it into a merge."""
    state = probe(cwd, look_up_pr=False)
    decision = decide(state, skip_reason, since_ref)
    if decision.action != REBASE:
        return state, decision
    state = _with_pr_signal(cwd, state, GH_TIMEOUT_SECONDS)
    return state, decide(state, skip_reason, since_ref)
