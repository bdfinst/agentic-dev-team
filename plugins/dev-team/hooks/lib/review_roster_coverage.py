"""Lens-roster coverage for the PR-time review gate.

The gate must not trust the orchestrator's own choice of which lenses to
dispatch. This module reads the branch diff once (`read_branch_diff`) and
recomputes the roster the diff requires with
`skills/code-review/scripts/required_roster.py` — the same function
`/code-review` step 3 dispatches from — so the gate can compare it with the
lenses the dispatch ledger recorded.

Fails closed: every failure to compute the roster returns `None`, never an
empty roster. Stdlib-only.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from name_status import evaluate as _evaluate_name_status

_CODE_REVIEW_SCRIPTS = (
    Path(__file__).resolve().parents[2] / "skills" / "code-review" / "scripts"
)


class BranchDiff(NamedTuple):
    """One branch diff, as the roster needs it: paths, added paths, the
    `--numstat` lines, and the `--no-color` patch."""

    files: list[str]
    added: list[str]
    numstat: str
    patch: str


def read_branch_diff(run_diff: Callable[[list[str]], str]) -> BranchDiff:
    """Read the branch diff through `run_diff(flags) -> stdout`, which runs
    `git diff <flags> <range>` and raises on any git failure."""
    changes = _evaluate_name_status(run_diff(["--name-status"]).splitlines())
    return BranchDiff(
        files=[f["path"] for f in changes["files"]],
        added=list(changes["added"]),
        numstat=run_diff(["--numstat"]),
        patch=run_diff(["--no-color"]),
    )


def _import_required_roster():
    """Import the roster module without leaving its directories on
    `sys.path`: in-process callers (the lane check) require it unchanged."""
    saved_path = list(sys.path)
    try:
        sys.path.append(str(_CODE_REVIEW_SCRIPTS))
        import required_roster  # type: ignore[import-not-found]
    finally:
        sys.path[:] = saved_path
    return required_roster


def roster_for(diff: BranchDiff, root: str | None) -> list[str] | None:
    """The lens roster `diff` requires, or `None` when it cannot be
    computed completely."""
    try:
        result = _import_required_roster().required_roster(
            diff.files, diff.added, diff.numstat, diff.patch, root=root
        )
    except Exception:  # noqa: BLE001 - fail closed: no roster is not an empty roster
        return None
    return None if result is None else list(result["lenses"])


def missing_lenses(roster: list[str], dispatched) -> list[str]:
    """Roster lenses absent from `dispatched`, in roster order."""
    return [lens for lens in roster if lens not in dispatched]
