"""Skill prose must not tell the agent to commit ignored files, sweep the whole
tree, depend on unstored data, or commit autonomously on the default branch."""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT

SKILLS = PLUGIN_ROOT / "skills"


def _text(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text()


def _section(text: str, start: str, end: str) -> str:
    a = text.index(start)
    return text[a : text.index(end, a)]


def test_fix_closure_force_adds_the_exact_triage_record_path():
    text = _text("fix")
    assert re.search(r"git add -f -- <record-path>", text)
    assert "intentionally tracked" in text


def test_build_checkpoint_stages_explicit_paths_from_a_named_source():
    text = _text("build")
    assert "Commit the current working tree as-is" not in text
    assert "commit the current working tree as a checkpoint" not in text
    assert text.count("git add -- <paths>") >= 2
    assert "git diff --name-only <build-start-sha>" in text


def test_build_persists_assumptions_per_plan_and_pr_reads_that_file():
    assert ".claude/memory/decisions-<plan-slug>.md" in _text("build")
    assert ".claude/memory/decisions-<plan-slug>.md" in _text("pr")


def test_branch_guards_derive_default_branch_and_branch_from_origin():
    for name in ("build", "ship"):
        text = _text(name)
        assert "git branch --show-current" in text, name
        assert "git symbolic-ref --short refs/remotes/origin/HEAD" in text, name
        assert "gh repo view" in text, name
        assert "git fetch origin <default>" in text, name
        assert "git switch -c" in text and "origin/<default>" in text, name


def test_ship_branch_guard_runs_after_resume_guard_and_reuses_existing_branch():
    text = _text("ship")
    assert text.index("#### 1a. Resume guard") < text.index("#### 1c. Branch guard")
    guard = _section(text, "#### 1c. Branch guard", "### 2. Spec")
    assert "git show-ref --verify --quiet refs/heads/issue-<N>" in guard
    assert "git switch issue-<N>" in guard
    assert "BRANCH_GUARD_FAILED" in guard
    assert "Bash(git switch *)" in text.split("---")[1]
    assert "Bash(git show-ref *)" in text.split("---")[1]


def test_autoship_matches_the_ship_failure_marker():
    assert "BRANCH_GUARD_FAILED" in _text("autoship")
