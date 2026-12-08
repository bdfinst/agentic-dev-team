"""Ported from tests/agents/agent_audit_metadata_tests.bats (issue #675)."""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"


# contract-pin: schema-field: Context needs, read by hooks/eval_compliance_check.py
def test_claude_setup_review_has_context_needs_project_structure() -> None:
    text = (AGENTS / "claude-setup-review.md").read_text(encoding="utf-8")
    assert "Context needs: project-structure" in text


# contract-pin: schema-field: Enforcement: script body line, read by scripts/check_agent_tool_mapping.py
def test_orchestrator_declares_enforcement_script_and_implemented_by() -> None:
    # The orchestrator was converted to a script-enforced prose spec (PR #462):
    # it is no longer a persona-driven team agent, so instead of a "You are"
    # persona it declares a body-level `Enforcement: script` (not
    # frontmatter — issue #1333) and points at its implementation.
    text = (AGENTS / "orchestrator.md").read_text(encoding="utf-8")
    assert re.search(r"^Enforcement:\s*script", text, re.MULTILINE)
    assert re.search(r"^> \*\*Implemented by:\*\*", text, re.MULTILINE)
