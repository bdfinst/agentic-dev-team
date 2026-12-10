"""Non-standard agent body declarations must be documented (issue #732).

`Cites:` (used by ~32 agents) and `Enforcement: script` (used by a few agents)
are intentional internal tooling metadata read by `scripts/citation_lint.py`
and the "Implemented by:" agent convention respectively — not schema errors.
Both are body-level declarations, not frontmatter (issue #1333 — neither is
part of the official Claude Code sub-agent contract). This guard checks that
`agent_info.md` names, for each declaration, scripts that exist, and that at
least one agent file uses the declaration, so a future contributor auditing
agent frontmatter doesn't mistake either for drift.
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
DOC = PLUGIN_ROOT / "docs" / "agent_info.md"
AGENTS = sorted((PLUGIN_ROOT / "agents").glob("*.md"))


def test_agent_info_doc_names_the_cites_linter_and_agents_use_the_declaration() -> None:
    text = DOC.read_text(encoding="utf-8")
    assert "`scripts/citation_lint.py`" in text
    assert (REPO_ROOT / "scripts" / "citation_lint.py").is_file()
    cites = re.compile(r"^Cites:\s*\[.+\]\s*$", re.MULTILINE)
    users = [a.name for a in AGENTS if cites.search(a.read_text(encoding="utf-8"))]
    assert users, "no agent file carries a `Cites: [...]` declaration"


def test_agent_info_doc_enforcement_scripts_exist_and_agents_use_the_declaration() -> (
    None
):
    text = DOC.read_text(encoding="utf-8")
    bullet = text.split("- **`Enforcement: script`**", 1)[1].split("\n\n", 1)[0]
    scripts = re.findall(r"`\$\{CLAUDE_PLUGIN_ROOT\}/(scripts/\w+\.py)`", bullet)
    assert scripts, "the Enforcement bullet names no implementing script"
    for script in scripts:
        assert (PLUGIN_ROOT / script).is_file(), script
    enforcement = re.compile(r"^Enforcement:\s*script\s*$", re.MULTILINE)
    users = [
        a.name for a in AGENTS if enforcement.search(a.read_text(encoding="utf-8"))
    ]
    assert users, "no agent file carries an `Enforcement: script` declaration"
