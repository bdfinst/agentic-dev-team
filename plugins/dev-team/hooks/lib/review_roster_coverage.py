"""Lens-roster coverage for the PR-time review gate.

The gate must not trust the orchestrator's own choice of which lenses to
dispatch. This module recomputes the roster `/code-review` is required to
dispatch for a branch diff — the same `select_lenses.resolve_lenses` call
`/code-review` step 3 makes, fed the same changed and added paths — so the
gate can compare it with the lenses the dispatch ledger recorded.

Not covered: lenses added on top of the resolver's roster by other rules
(the manifest-governed framework-reactivity lenses and the SQL detector's
`sql-review`). The gate requires the resolver's roster; it does not yet
require those additions.

Fails closed: every failure to compute the roster returns `None`, never an
empty roster. Stdlib-only.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"

# Resolver warnings that mean the roster is incomplete, not merely annotated.
_UNREADABLE_PREFIXES = (
    "unreadable-registry:",
    "unreadable-files-from:",
    "unreadable-added-from:",
)


def _import_select_lenses():
    """Import the resolver without leaving its directories on `sys.path`:
    in-process callers (the lane check) require `sys.path` unchanged."""
    saved_path = list(sys.path)
    try:
        sys.path.append(str(_SCRIPTS_DIR))
        import select_lenses  # type: ignore[import-not-found]
    finally:
        sys.path[:] = saved_path
    return select_lenses


def roster_for(
    files: list[str], added: list[str] | None, root: str | None
) -> list[str] | None:
    """The resolver's lens roster for a changeset, or `None` when it cannot
    be computed completely. `added=None` means no change-type data: added-only
    lenses then match like plain globs (the resolver's fail-safe widening)."""
    try:
        select_lenses = _import_select_lenses()
        lenses, warnings = select_lenses.resolve_lenses(
            files, None if added is None else set(added), root=root
        )
    except Exception:  # noqa: BLE001 - fail closed: no roster is not an empty roster
        return None
    if any(w.startswith(_UNREADABLE_PREFIXES) for w in warnings):
        return None
    return list(lenses)


def missing_lenses(roster: list[str], dispatched) -> list[str]:
    """Roster lenses absent from `dispatched`, in roster order."""
    return [lens for lens in roster if lens not in dispatched]
