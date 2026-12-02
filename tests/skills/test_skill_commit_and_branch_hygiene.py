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


def _frontmatter(name: str) -> str:
    return _text(name).split("---")[1]


def _guard_commands(guard: str) -> set[str]:
    """Every `git <sub>` / `gh <a> <b>` invocation named in backticks."""
    found = set()
    for code in re.findall(r"`([^`]+)`", guard):
        m = re.match(r"(git [a-z-]+|gh [a-z]+ [a-z]+)\b", code)
        if m:
            found.add(m.group(1))
    return found


def test_ship_guard_commands_are_all_allowed_tools():
    text = _text("ship")
    guard = _section(text, "#### 1c. Branch guard", "### 2. Spec")
    commands = _guard_commands(guard)
    assert {"git symbolic-ref", "gh repo view", "git rev-list", "git merge"} <= commands
    allowed = _frontmatter("ship")
    for command in commands:
        assert f"Bash({command} *)" in allowed, command


def test_build_checkpoint_stages_explicit_paths_from_a_named_source():
    text = _text("build")
    assert "Commit the current working tree as-is" not in text
    assert "commit the current working tree as a checkpoint" not in text
    assert text.count("git add -- <paths>") >= 2
    assert "git diff --name-only <build-start-sha>" in text
    assert "git ls-files --others --exclude-standard" in text
    assert "git status --porcelain" in text
    assert ".claude/memory/build-start-<plan-slug>.json" in text


def test_build_guard_follows_plan_discovery_and_persists_start_state():
    text = _text("build")
    assert text.index("### 1. Find the plan") < text.index("### 1.2. Branch guard")
    guard = _section(text, "### 1.2. Branch guard", "### 1.5.")
    assert "git rev-list --count origin/<default>..<default>" in guard
    assert "git merge --no-edit origin/<default>" in guard
    assert "reuse" in guard


def test_build_decisions_file_has_one_writer_and_resets_per_build():
    text = _text("build")
    assert "sole writer" in text
    assert "## Step <N>" in text
    assert "truncate" in text


def test_pr_names_plan_slug_source_and_missing_file_behavior():
    text = _text("pr")
    assert ".claude/memory/decisions-<plan-slug>.md" in text
    assert "no assumptions recorded" in text
    assert "build/" in text


def test_fix_forces_add_only_when_the_record_is_ignored():
    assert "git check-ignore -q <record-path>" in _text("fix")


def test_branch_guards_derive_default_branch_and_branch_from_origin():
    for name in ("build", "ship"):
        text = _text(name)
        assert "git branch --show-current" in text, name
        assert "git symbolic-ref --short refs/remotes/origin/HEAD" in text, name
        assert "gh repo view" in text, name
        assert "git fetch origin <default>" in text, name
        assert "git switch -c" in text and "origin/<default>" in text, name


def test_ship_branch_guard_runs_after_resume_guard_and_handles_both_targets():
    text = _text("ship")
    assert text.index("#### 1a. Resume guard") < text.index("#### 1c. Branch guard")
    guard = _section(text, "#### 1c. Branch guard", "### 2. Spec")
    assert "git show-ref --verify --quiet refs/heads/<target>" in guard
    assert "git switch <target>" in guard
    assert "git switch -c <target> origin/<default>" in guard
    assert "ship/<slug>" in guard and "<slug>" in guard.split("ship/<slug>")[1]
    assert "git rev-list --count origin/<default>..<default>" in guard
    assert "git merge --no-edit origin/<default>" in guard
    assert "BRANCH_GUARD_FAILED" in guard
    assert guard.lstrip().split("\n")[2][0].isalpha(), "open with a prose sentence"


def test_autoship_routes_the_marker_through_existing_failure_handling():
    text = _text("autoship")
    assert text.index("capture the full output of `/ship` as `ship_output`") < text.index(
        "BRANCH_GUARD_FAILED"
    )
    assert "Step 3d.1" in text[text.index("BRANCH_GUARD_FAILED") :][:400]
