"""Lens-roster coverage for the PR-time review gate.

The gate must not trust the orchestrator's own choice of which lenses to
dispatch. This module recomputes the roster a branch diff requires (read with
`branch_diff.read_branch_diff`) with
`skills/code-review/scripts/required_roster.py` — the same function
`/code-review` step 3 dispatches from — so the gate can compare it with the
lenses the dispatch ledger recorded.

Lens names and dispatch-ledger agent names are the same identifiers: a lens
is the review agent of that name. Under `DEV_TEAM_REVIEW_ENGINE=vet` a vet
partition reviewer's dispatch also covers the lenses it has cards for
(`review_engine`).

Fails closed: every failure to compute the roster returns `None`, never an
empty roster. Stdlib-only.
"""

from __future__ import annotations

import sys
from pathlib import Path

from branch_diff import BranchDiff
from review_engine import covering_agents, current_engine

_CODE_REVIEW_SCRIPTS = (
    Path(__file__).resolve().parents[2] / "skills" / "code-review" / "scripts"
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
        result = _import_required_roster().roster_from_diff(diff, root)
    except Exception:  # noqa: BLE001 - fail closed: no roster is not an empty roster
        return None
    return None if result is None else list(result["lenses"])


def missing_lenses(
    roster: list[str], dispatched_agents, engine: str | None = None
) -> list[str]:
    """Roster lenses with no covering dispatch in `dispatched_agents`, in
    roster order. `engine` defaults to `review_engine.current_engine()`."""
    engine = current_engine() if engine is None else engine
    dispatched = set(dispatched_agents)
    return [
        lens for lens in roster if not covering_agents(lens, engine) & dispatched
    ]
