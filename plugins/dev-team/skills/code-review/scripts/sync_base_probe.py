"""The I/O boundary of base sync: read a ``BranchState`` from git and ``gh``.

The default base comes only from ``review_gate_hash.default_base_ref()``, so
the update base and the review gate base cannot disagree.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

# Imported first: it puts hooks/lib on sys.path for review_gate_hash.
import sync_base_git as g
from review_gate_hash import default_base_ref  # type: ignore[import-not-found]
from sync_base_decide import REMOTE_PREFIX, BranchState

GH_TIMEOUT_SECONDS = 30


def _has_upstream(cwd: Path | None, branch: str) -> bool:
    """True when the upstream names this branch on a real remote.

    A branch cut from ``origin/main`` tracks it but was never pushed, so a
    merge ref naming another branch, or a ``.`` (local) remote, does not count.
    """
    remote = g._git_out(cwd, "config", "--get", f"branch.{branch}.remote")
    merge = g._git_out(cwd, "config", "--get", f"branch.{branch}.merge")
    return remote not in (None, ".") and merge == f"{g.HEADS_PREFIX}{branch}"


def _has_remote_branch(cwd: Path | None, branch: str) -> bool:
    ref = f"refs/remotes/{REMOTE_PREFIX}{branch}"
    return g._git_out(cwd, "rev-parse", "--verify", "-q", ref) is not None


def _open_pr(cwd: Path | None, branch: str, timeout: float) -> bool | None:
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


def probe(
    cwd: Path | None = None, gh_timeout: float = GH_TIMEOUT_SECONDS
) -> BranchState:
    """Read the branch state of the repository at ``cwd`` (default: the CWD).

    ``gh_timeout`` bounds the pull-request lookup; a lookup that runs out reads
    as a failed lookup, which counts as published."""
    rebasing = g._rebasing(cwd)
    branch = g._current_branch(cwd, rebasing)
    pr = None if branch is None else _open_pr(cwd, branch, gh_timeout)
    return BranchState(
        branch=branch,
        default_base=default_base_ref(cwd),
        head_sha=g._head(cwd),
        dirty_files=g._dirty_files(cwd),
        has_upstream=branch is not None and _has_upstream(cwd, branch),
        has_remote_branch=branch is not None and _has_remote_branch(cwd, branch),
        has_open_pr=pr is True,
        pr_lookup_failed=branch is not None and pr is None,
        rebase_in_progress=rebasing,
        merge_in_progress=g._exists(cwd, "MERGE_HEAD"),
        record=g._read_record(cwd),
    )
