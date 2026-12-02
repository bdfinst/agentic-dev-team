"""An agent instructed to write files must hold a tool that can write them."""

import re
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[2] / "plugins/dev-team/agents"
WRITE_INSTRUCTION = re.compile(r"^- Write .* to files", re.MULTILINE)
# A scoped grant such as Bash(graphify *) cannot write files; only these can.
WRITING_TOOLS = ("Write", "Edit", "Bash")


def _tools(text: str) -> list[str]:
    m = re.search(r"^tools:\s*(.+)$", text, re.MULTILINE)
    return [t.strip() for t in m.group(1).split(",")] if m else []


def test_agents_told_to_write_files_have_a_write_capable_tool():
    offenders = []
    for path in sorted(AGENTS.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if not WRITE_INSTRUCTION.search(text):
            continue
        if not any(t in WRITING_TOOLS for t in _tools(text)):
            offenders.append(path.name)
    assert offenders == []


def test_scoped_bash_is_not_write_capable():
    assert not any(t in WRITING_TOOLS for t in _tools("tools: Read, Bash(graphify *)\n"))


def test_claude_setup_review_agent_and_skill_run_no_code_and_claim_no_script():
    agent = (AGENTS / "claude-setup-review.md").read_text(encoding="utf-8")
    assert not any(t.startswith("Bash") for t in _tools(agent))
    assert "Enforcement: script" not in agent
    assert "Implemented by" not in agent
    assert "maintainer" in agent
    skill = (AGENTS.parent / "skills/claude-setup-review/SKILL.md").read_text(encoding="utf-8")
    assert "Bash" not in skill.split("---")[1]
    assert "claude_setup_review.py" not in skill
