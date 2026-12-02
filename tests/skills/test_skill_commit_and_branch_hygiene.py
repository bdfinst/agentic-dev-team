"""Skill prose must not tell the agent to commit ignored files, sweep the whole
tree, depend on unstored data, or commit autonomously on the default branch."""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT

SKILLS = PLUGIN_ROOT / "skills"


def _text(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text()


def test_fix_closure_commit_force_adds_the_gitignored_record():
    text = _text("fix")
    assert re.search(r"git add -f", text), "record lives under an ignored dir"


def test_build_dead_end_checkpoint_stages_only_this_builds_files():
    text = _text("build")
    assert "Commit the current working tree as-is" not in text
    assert "commit the current working tree as a checkpoint" not in text
    assert text.count("never `git add -A`") >= 2


def test_build_persists_step_assumptions_and_pr_reads_them():
    assert ".claude/memory/decisions.md" in _text("build")
    assert ".claude/memory/decisions.md" in _text("pr")


def test_build_ship_autoship_guard_the_default_branch():
    for name in ("build", "ship", "autoship"):
        text = _text(name)
        assert "Branch guard" in text, name
