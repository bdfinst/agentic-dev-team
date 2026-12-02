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
    assert text.count("git add -A -- <paths>") >= 2
    assert ".claude/memory/**" in text
    assert "overlap" in text
    assert "git diff --name-only <build-start-sha>" in text
    assert "git ls-files --others --exclude-standard" in text
    assert "git status --porcelain" in text
    assert ".claude/memory/build-start-<plan-slug>.json" in text


def test_build_guard_follows_plan_discovery_and_persists_start_state():
    text = _text("build")
    assert text.index("### 1. Find the plan") < text.index("### 1.2. Branch guard")
    guard = _section(text, "### 1.2. Branch guard", "### 1.5.")
    assert "git rev-list --count origin/<default>..HEAD" in guard
    assert "git merge --no-edit origin/<default>" in guard
    assert "git merge-base --is-ancestor <sha> HEAD" in guard
    assert "git merge --abort" in guard
    assert "BRANCH_GUARD_FAILED" in guard
    assert "git status --porcelain" in guard
    assert "rm .claude/memory/build-start-<plan-slug>.json" in text


def test_build_decisions_file_has_one_writer_and_resets_per_build():
    text = _text("build")
    assert "sole writer" in text
    assert "## Step <N>" in text
    assert "truncate" in text


def test_pr_names_plan_slug_source_and_missing_file_behavior():
    text = _text("pr")
    assert ".claude/memory/decisions-<plan-slug>.md" in text
    assert "no assumptions recorded" in text
    assert "basename without `.md`" in text


def test_fix_verifies_the_record_is_staged_and_retries_with_force():
    text = _text("fix")
    assert "git diff --cached --quiet -- <record-path>" in text
    assert "git check-ignore -q -- <record-path>" in text
    assert "nothing to commit" in text.lower()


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
    assert "git rev-list --count origin/<default>..HEAD" in guard
    assert "git merge --no-edit origin/<default>" in guard
    assert "git merge --abort" in guard
    assert guard.index("git merge --abort") < guard.rindex("BRANCH_GUARD_FAILED")
    assert "issue-<first>" in guard
    assert "`untitled`" in guard
    assert re.search(r"issue-<M>", guard)
    assert "BRANCH_GUARD_FAILED" in guard
    assert guard.lstrip().split("\n")[2][0].isalpha(), "open with a prose sentence"


def test_autoship_routes_the_marker_through_existing_failure_handling():
    text = _text("autoship")
    assert text.index("capture the full output of `/ship` as `ship_output`") < text.index(
        "BRANCH_GUARD_FAILED"
    )
    assert "Step 3d.1" in text[text.index("BRANCH_GUARD_FAILED") :][:400]


def test_autoship_returns_to_default_branch_between_units():
    text = _text("autoship")
    assert "git switch <default>" in text
    assert "git status --porcelain" in text
    allowed = _frontmatter("autoship")
    for tool in ("git status", "git switch", "git symbolic-ref"):
        assert f"Bash({tool} *)" in allowed, tool


def test_build_start_state_is_written_only_when_missing_or_stale():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "Write the file and truncate the decisions file only when" in guard
    assert "otherwise leave both untouched" in guard
    assert "git branch --show-current" in guard.split("Start state")[0].split("never continue")[1] or (
        guard.count("git branch --show-current") >= 2
    )
    assert "git status --porcelain" in guard.split("Start state")[0]
    assert "overlap escalates by design" in _text("build")


def test_build_dispatch_paragraph_has_no_run_on_dash_into_sentence():
    assert "silently — The orchestrator" not in _text("build")


def test_ship_guard_skips_only_for_monitor_and_defines_other_units_branch():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "only when 1a chose `monitor`" in guard
    assert "`resume` verdict still runs" in guard
    assert "another unit's branch" in guard
    assert "unrelated non-default branch" in guard
    assert "ask the user" in guard.split("unrelated non-default branch")[1]


def test_autoship_blocks_only_the_unit_with_its_own_leftovers():
    text = _text("autoship")
    tail = text[text.index("After each unit's outcome") :][:1500]
    assert "leftovers" in tail
    assert "autoship:blocked" in tail
