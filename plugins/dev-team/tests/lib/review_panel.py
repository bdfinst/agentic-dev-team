"""The full review-lens panel, for tests that need the PR gate to open.

The PR gate requires every lens the resolver computes for a branch diff.
Fixtures that only need "a review that passes" dispatch every lens the
resolver can ever return, so they hold for any diff.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.append(str(_SCRIPTS_DIR))

import select_lenses  # type: ignore[import-not-found]


def full_review_panel() -> tuple[str, ...]:
    """Every lens in the resolver's roster, in registry order."""
    roster, warnings = select_lenses.build_review_roster(
        _SCRIPTS_DIR.parent / "agents",
        _SCRIPTS_DIR.parent / "knowledge" / "agent-registry.md",
    )
    assert not warnings, warnings
    return tuple(name for name, _scope, _is_opus in roster)
