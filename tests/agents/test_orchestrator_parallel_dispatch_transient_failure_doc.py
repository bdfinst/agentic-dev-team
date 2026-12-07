"""Documentation gate for issue #1609: the orchestrator's parallel
implementation-dispatch guidance lives in `knowledge/three-phase-workflow.md`
§ Phase 3: Implement, which `agents/orchestrator.md` loads on demand (#2011).
Pins the Agent tool's `isolation: "worktree"` parameter and the orchestrator's
anchor at that section, so the on-demand path still resolves.

Hermetic: this suite is a read-only check against checked-in files; no git
ops, no fs mutation.
"""

from __future__ import annotations

from _repo_root import REPO_ROOT

PLUGIN = REPO_ROOT / "plugins" / "dev-team"
ORCH = PLUGIN / "agents" / "orchestrator.md"
PHASES = PLUGIN / "knowledge" / "three-phase-workflow.md"


def _text() -> str:
    return PHASES.read_text(encoding="utf-8")


# contract-pin: schema-field: isolation: "worktree" Agent tool parameter named in three-phase-workflow.md
def test_orchestrator_still_recommends_worktree_isolation_for_parallel_units() -> None:
    text = _text()
    assert 'isolation: "worktree"' in text


# contract-pin: anchor: orchestrator.md pointer to three-phase-workflow.md#phase-3-implement
def test_orchestrator_points_at_the_phase_3_section_carrying_this_guidance() -> None:
    # The on-demand path: the always-on agent body must name the exact
    # anchor a session resolves to reach the guidance above.
    orch = ORCH.read_text(encoding="utf-8")
    assert (
        "${CLAUDE_PLUGIN_ROOT}/knowledge/three-phase-workflow.md#phase-3-implement"
        in orch
    )
