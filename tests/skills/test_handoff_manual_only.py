"""/handoff is manual only: the skill says so (#2177, ADR 0043)."""

from __future__ import annotations

from skill_doc_helpers import PLUGIN_ROOT

HANDOFF = PLUGIN_ROOT / "skills" / "handoff" / "SKILL.md"


def _when_to_summarize() -> str:
    text = HANDOFF.read_text(encoding="utf-8")
    start = text.index("### When to Summarize")
    end = text.index("### Writing Summaries")
    return text[start:end]


# contract-pin: command: /handoff, the slash command the user types, which the skill states is manual-only so nothing else triggers it
def test_when_to_summarize_says_manual():
    section = _when_to_summarize()
    assert "`/handoff` is manual" in section


def test_when_to_summarize_points_at_an_existing_setup_skill():
    assert "/dev-team:setup" in _when_to_summarize()
    assert (PLUGIN_ROOT / "skills" / "setup" / "SKILL.md").is_file()
