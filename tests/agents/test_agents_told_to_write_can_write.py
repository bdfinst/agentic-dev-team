"""An agent instructed to write files must hold a tool that can write them."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _plugin_dirs import frontmatter_block

AGENTS = Path(__file__).resolve().parents[2] / "plugins/dev-team/agents"
# A bullet that tells the agent to write/save/persist something to a file or path.
WRITE_INSTRUCTION = re.compile(
    r"^- (?:Write|Save|Persist|Record)\b.*(?:\bfiles?\b|\.md\b|\.json\b|`[^`]*/[^`]*`)",
    re.MULTILINE,
)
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
    assert not any(
        t in WRITING_TOOLS for t in _tools("tools: Read, Bash(graphify *)\n")
    )


def test_claude_setup_review_agent_and_skill_run_no_code_and_claim_no_script():
    agent = (AGENTS / "claude-setup-review.md").read_text(encoding="utf-8")
    assert not any(t.startswith("Bash") for t in _tools(agent))
    assert "Enforcement: script" not in agent
    assert "Implemented by" not in agent
    assert "maintainer" in agent
    skill = (AGENTS.parent / "skills/claude-setup-review/SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "Bash" not in frontmatter_block(
        AGENTS.parent / "skills/claude-setup-review/SKILL.md"
    )
    assert "claude_setup_review.py" not in skill


def test_write_instruction_pattern_matches_verbs_and_paths():
    assert WRITE_INSTRUCTION.search("- Write specs to files, not chat.")
    assert WRITE_INSTRUCTION.search("- Save the report to `.dev-team-reports/x.md`.")
    assert WRITE_INSTRUCTION.search("- Persist results to out.json")
    assert not WRITE_INSTRUCTION.search("- Read the files first.")


def test_setup_review_agent_names_its_script_with_the_plugin_root_or_no_path():
    agent = (AGENTS / "claude-setup-review.md").read_text(encoding="utf-8")
    assert "`scripts/claude_setup_review.py`" not in agent


def test_a_read_only_agent_with_a_write_bullet_is_flagged(tmp_path):
    agent = tmp_path / "ro.md"
    agent.write_text(
        "---\nname: ro\ntools: Read, Grep, Glob\n---\n\n- Write notes to files, not chat.\n",
        encoding="utf-8",
    )
    text = agent.read_text(encoding="utf-8")
    assert WRITE_INSTRUCTION.search(text)
    assert not any(t in WRITING_TOOLS for t in _tools(text))


# Limits of WRITE_INSTRUCTION: it only sees list bullets that start with a write
# verb (Write/Save/Persist/Record) and mention a file, a .md/.json name or a
# backticked path. Prose such as "the report goes in docs/" or a bullet that
# starts with another verb ("Produce a report in ...") is not detected.
def test_write_instruction_known_limits():
    assert not WRITE_INSTRUCTION.search("- Produce a report in `docs/out.md`.")
    assert not WRITE_INSTRUCTION.search("Write specs to files, not chat.")


def test_data_flow_tracer_states_that_graphify_scoping_is_by_instruction():
    text = (AGENTS / "data-flow-tracer.md").read_text(encoding="utf-8")
    assert "never edits code or writes files" not in text
    assert "by instruction" in text.split("---", 2)[1]
