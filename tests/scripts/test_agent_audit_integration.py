"""Pins agent-audit's SKILL.md wiring to the Python review scripts it names:
each script the skill references must exist under the plugin's scripts dir, and
the skill must not dispatch the review agents those scripts replace.

Ported from tests/scripts/agent_audit_integration_tests.bats (issue #676).
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

PLUGIN_SCRIPTS = REPO_ROOT / "plugins" / "dev-team" / "scripts"
SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "agent-audit" / "SKILL.md"


def _text() -> str:
    return SKILL.read_text()


def _dispatches(skill_text: str, agent_id: str) -> list[str]:
    """Dispatch phrasings of ``agent_id`` in the skill text, negated ones excluded."""
    flat = re.sub(r"\s+", " ", skill_text)
    ident = re.escape(agent_id)
    pattern = re.compile(
        rf"(?:Agent:|subagent_type:)\s*`?{ident}(?![\w-])"
        rf"|\bdispatch(?:es|ing)?\s+(?:the\s+)?`?{ident}(?![\w-])"
    )
    return [
        m.group(0)
        for m in pattern.finditer(flat)
        if not re.search(r"\b(?:not|never)\b\W*$", flat[: m.start()])
    ]


def test_agent_audit_skill_references_claude_setup_review_py() -> None:
    assert "scripts/claude_setup_review.py" in _text()
    assert (PLUGIN_SCRIPTS / "claude_setup_review.py").is_file()


def test_agent_audit_skill_references_token_efficiency_review_py() -> None:
    assert "scripts/token_efficiency_review.py" in _text()
    assert (PLUGIN_SCRIPTS / "token_efficiency_review.py").is_file()


# contract-pin: command: claude-setup-review agent the Agent tool dispatches; this skill must not
def test_agent_audit_skill_does_not_dispatch_claude_setup_review_agent() -> None:
    assert not _dispatches(_text(), "claude-setup-review")


# contract-pin: command: token-efficiency-review agent the Agent tool dispatches; this skill must not
def test_agent_audit_skill_does_not_dispatch_token_efficiency_review_agent() -> None:
    assert not _dispatches(_text(), "token-efficiency-review")


def test_agent_audit_skill_references_review_agent_mcp_check() -> None:
    assert "scripts/check_review_agent_mcp_tools.py" in _text()
    assert (PLUGIN_SCRIPTS / "check_review_agent_mcp_tools.py").is_file()


def test_agent_audit_skill_references_agent_tool_mapping_check() -> None:
    assert "scripts/check_agent_tool_mapping.py" in _text()
    assert (PLUGIN_SCRIPTS / "check_agent_tool_mapping.py").is_file()
