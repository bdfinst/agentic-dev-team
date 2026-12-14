"""Referential-integrity sensor for the approach-contract knowledge file.

decision-defaults.md is only useful if the discovery/classification surfaces
reference it, so this keeps the file present and wired in.

Ported from tests/repo/decision_defaults_refs_test.bats (#673).
"""

from __future__ import annotations

import re
from pathlib import Path

from _repo_root import REPO_ROOT

PLUGIN = REPO_ROOT / "plugins" / "dev-team"
KNOWLEDGE = PLUGIN / "knowledge" / "decision-defaults.md"


def _plugin_root_refs(doc: Path) -> set[Path]:
    """Files the `${CLAUDE_PLUGIN_ROOT}/...` references in `doc` resolve to."""
    refs = re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]*\w)", doc.read_text())
    return {PLUGIN / ref for ref in refs}


def _registry_refs(doc: Path) -> set[Path]:
    """Files named by the backticked plugin-relative paths in `doc`."""
    return {
        PLUGIN / ref for ref in re.findall(r"`(knowledge/[\w./-]*\w)`", doc.read_text())
    }


def test_decision_defaults_md_exists() -> None:
    assert KNOWLEDGE.is_file()


def test_orchestrator_references_decision_defaults() -> None:
    assert KNOWLEDGE in _plugin_root_refs(PLUGIN / "agents" / "orchestrator.md")


def test_product_manager_references_decision_defaults() -> None:
    assert KNOWLEDGE in _plugin_root_refs(PLUGIN / "agents" / "product-manager.md")


def test_plan_skill_references_decision_defaults() -> None:
    assert KNOWLEDGE in _plugin_root_refs(PLUGIN / "skills" / "plan" / "SKILL.md")


def test_decision_defaults_registered_in_agent_registry() -> None:
    assert KNOWLEDGE in _registry_refs(PLUGIN / "knowledge" / "agent-registry.md")


# contract-pin: command: gh pr merge --auto, the command that pr/SKILL.md tells the agent to run to arm auto-merge
def test_pr_skill_enables_auto_merge_by_default() -> None:
    assert "gh pr merge --auto" in (PLUGIN / "skills" / "pr" / "SKILL.md").read_text()


def test_ship_skill_exists_and_registered() -> None:
    assert (PLUGIN / "skills" / "ship" / "SKILL.md").is_file()
    # Skills Registry moved to knowledge/skills-registry.md; CLAUDE.md now has a
    # pointer.
    assert "`/ship`" in (PLUGIN / "knowledge" / "skills-registry.md").read_text()
