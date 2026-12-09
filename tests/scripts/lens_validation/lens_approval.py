"""Approve a lens run the way a person would: price it, then commit a record naming the estimate's hash."""

from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_validation_run
from lens_world import LensWorld
from model_effort.deps import Deps

APPROVER = "a-test-approver"
ISSUE_COMMENT = "https://github.com/example/repo/issues/1#issuecomment-1"
HASH_LINE = re.compile(r"^estimate hash: (\w+)$", re.MULTILINE)


def estimate_hash(world: LensWorld, deps: Deps, *args: str) -> str | None:
    """The hash `--estimate-only` prints for a run of `args`; `None` when planning refuses the run."""
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        exit_code = lens_validation_run.main(
            [*args, "--estimate-only", *world.path_flags], deps=deps
        )
    return HASH_LINE.search(stderr.getvalue()).group(1) if exit_code == 0 else None


def approve(
    world: LensWorld, deps: Deps, *args: str, approved_usd: float | None = None
) -> str | None:
    """Commit a record approving the estimate of a run of `args`; return its hash.

    The record approves exactly the estimate unless `approved_usd` says otherwise.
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
    world.approvals_dir.mkdir(exist_ok=True)
    record = world.approvals_dir / f"{estimate_id}.json"
    record.write_text(
        json.dumps(
            {
                "approver": APPROVER,
                "approved_usd": (
                    document["grand_total_usd"]
                    if approved_usd is None
                    else approved_usd
                ),
                "issue_comment_url": ISSUE_COMMENT,
                "hash": estimate_id,
                "lenses": [lens["lens"] for lens in document["lenses"]],
            }
        ),
        encoding="utf-8",
    )
    if not (world.root / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=world.root, check=True)
    subprocess.run(["git", "add", record.name], cwd=world.approvals_dir, check=True)
    return estimate_id
