"""Approve a lens run the way a person would: price it, then commit a record naming the estimate's hash."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
from collections.abc import Sequence
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_validation_run
from _audit_git_repo import git
from lens_world import LensWorld
from model_effort.deps import Deps
from model_effort.session import EXIT_USAGE

APPROVER = "a-test-approver"
ISSUE_COMMENT = "https://github.com/example/repo/issues/1#issuecomment-1"
# An approval far above any estimate a test prices, so only a test of the ceiling is bounded by it.
GENEROUS_APPROVAL_USD = 100.0


def init_git_repo(root: Path) -> None:
    """Make `root` a git repository that can commit, once."""
    if (root / ".git").exists():
        return
    git(root, "init", "-q")
    git(root, "config", "user.email", "approver@example.com")
    git(root, "config", "user.name", "Approver")


def commit_file(root: Path, path: Path) -> None:
    """Commit `path` alone, in the repository at `root`."""
    init_git_repo(root)
    git(root, "add", "--", str(path))
    git(root, "commit", "-q", "--allow-empty", "-m", f"approve {path.name}")


def record_document(
    estimate_hash: str,
    lenses: Sequence[str],
    approved_usd: float,
    *,
    recorded_hash: str | None = None,
) -> dict:
    """The approval record of `estimate_hash`; `recorded_hash` is the hash written inside it."""
    return {
        "approver": APPROVER,
        "approved_usd": approved_usd,
        "issue_comment_url": ISSUE_COMMENT,
        "hash": recorded_hash or estimate_hash,
        "lenses": list(lenses),
    }


def write_record(directory: Path, file_hash: str, document: dict) -> Path:
    """Write `document` as `<directory>/<file_hash>.json`, uncommitted."""
    directory.mkdir(exist_ok=True)
    path = directory / f"{file_hash}.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def estimate_hash(world: LensWorld, deps: Deps, *args: str) -> str | None:
    """The hash of the estimate `--estimate-only` writes for a run of `args`.

    `None` when planning refuses the run (exit 2).

    Raises:
        AssertionError: the estimate run failed in any other way.
    """
    shutil.rmtree(world.estimates_dir, ignore_errors=True)
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        exit_code = lens_validation_run.main(
            [*args, "--estimate-only", *world.path_flags], deps=deps
        )
    if exit_code == EXIT_USAGE:
        return None
    assert exit_code == 0, f"--estimate-only exited {exit_code}:\n{stderr.getvalue()}"
    [written] = world.estimates_dir.glob("*.json")
    return json.loads(written.read_text(encoding="utf-8"))["hash"]


def approve(
    world: LensWorld,
    deps: Deps,
    *args: str,
    approved_usd: float = GENEROUS_APPROVAL_USD,
) -> str | None:
    """Commit a record approving `approved_usd` for the estimate of a run of `args`; return its hash.

    The world's directory becomes a git repository on first use. A run that
    planning refuses has no estimate to approve: nothing is committed, and the
    run's own refusal is what the caller sees.
    """
    estimate_id = estimate_hash(world, deps, *args)
    if estimate_id is None:
        return None
    document = json.loads(
        (world.estimates_dir / f"{estimate_id}.json").read_text(encoding="utf-8")
    )
    record = write_record(
        world.approvals_dir,
        estimate_id,
        record_document(
            estimate_id, [lens["lens"] for lens in document["lenses"]], approved_usd
        ),
    )
    commit_file(world.root, record)
    return estimate_id
