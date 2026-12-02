"""An agent instructed to write files must hold a tool that can write them."""

import re
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[2] / "plugins/dev-team/agents"
WRITE_INSTRUCTION = re.compile(r"^- Write .* to files", re.MULTILINE)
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
        if not any(
            t == w or t.startswith(w + "(") for t in _tools(text) for w in WRITING_TOOLS
        ):
            offenders.append(path.name)
    assert offenders == []
