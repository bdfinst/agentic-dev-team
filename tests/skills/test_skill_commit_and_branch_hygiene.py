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
    assert {
        "git symbolic-ref",
        "gh repo view",
        "git rev-list",
        "git status",
    } <= commands
    allowed = _frontmatter("ship")
    for command in commands:
        prefixes = [command, " ".join(command.split()[:2])]
        assert any(f"Bash({p} *)" in allowed for p in prefixes), command


def test_build_checkpoint_stages_explicit_paths_from_a_named_source():
    text = _text("build")
    assert "Commit the current working tree as-is" not in text
    assert "commit the current working tree as a checkpoint" not in text
    assert text.count("git add -A -- <paths>") >= 2
    assert ".claude/memory/**" in text
    assert "overlap" in text
    assert "git diff --name-only -z --no-renames <build-start-sha>" in text
    assert "git ls-files -z --others --exclude-standard" in text
    assert "git status --porcelain -z" in text
    assert "also modified" in text
    assert ".claude/memory/build-start-<plan-slug>.json" in text


def test_build_guard_follows_plan_discovery_and_persists_start_state():
    text = _text("build")
    assert text.index("### 1. Find the plan") < text.index("### 1.2. Branch guard")
    guard = _section(text, "### 1.2. Branch guard", "### 1.5.")
    assert "git rev-list --count origin/<default>..HEAD" in guard
    assert "git merge" not in guard.replace("git merge-base", ""), "switch only"
    assert "behind origin/<default>" in guard
    assert "git merge-base --is-ancestor <sha> HEAD" in guard
    assert "BRANCH_GUARD_FAILED" in guard
    assert "git status --porcelain -z" in guard
    assert "rm -f .claude/memory/build-start-<plan-slug>.json" in text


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
    assert "git check-ignore -v -- <record-path>" in text
    assert "/.dev-team-reports/*" in text
    assert "ask the user once" in text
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
    assert "git merge" not in guard, (
        "resume must not merge into a branch with an open PR"
    )
    assert "switch only" in guard
    assert "issue-<first>" in guard
    assert "`untitled`" in guard
    assert "autoship" not in guard.lower()
    assert "another unit" not in guard
    assert "BRANCH_GUARD_FAILED" in guard
    assert not guard.split("\n", 2)[2].startswith(("1.", "-")), (
        "open with prose, not a list"
    )


def test_build_start_state_is_written_only_when_missing_or_stale():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "To reset, write the file and create or truncate the decisions file" in guard
    assert "On a resume leave both untouched" in guard
    assert guard.count("git branch --show-current") >= 2
    steps = dict(re.findall(r"^\s+(\d+)\. (.*)$", guard, re.MULTILINE))
    status_no = next(n for n, t in steps.items() if "git status --porcelain" in t)
    switch_no = next(n for n, t in steps.items() if "git switch" in t)
    assert int(status_no) < int(switch_no)
    assert "its recorded `branch` equals the current branch" in guard
    assert "`**Status**: in-progress`" in guard
    assert "Bash" in _frontmatter("build").split("allowed-tools:")[1].split("\n")[0]
    assert "overlap escalates by design" in _text("build")


def test_build_dispatch_paragraph_has_no_run_on_dash_into_sentence():
    assert "silently — The orchestrator" not in _text("build")


def test_ship_guard_skips_only_for_monitor_and_defines_other_units_branch():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "only when 1a chose `monitor`" in guard
    assert "`resume` verdict still runs" in guard
    assert "autoship" not in guard.lower()
    assert "any other non-default branch is left as it is" in guard


def test_build_dirty_check_ignores_only_plan_files_and_memory():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    rule = guard.split("2. When the current branch equals")[1].split(
        "2. Run `git fetch"
    )[0]
    assert "git status --porcelain -z" in rule
    assert "the discovered plan file" in rule
    assert "`plans/`" in rule
    assert "`.claude/memory/`" in rule
    assert "any other dirty path" in rule
    assert "rename" in rule


def test_build_resets_start_state_on_a_non_resume_entry_and_records_a_run_marker():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert '"run"' in guard
    assert "Any other entry is a non-resume entry" in guard


def test_ship_asks_before_reusing_a_branch_already_merged_into_default():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "git branch --merged origin/<default>" in guard
    assert "ask the user" in guard.split("git branch --merged origin/<default>")[1]


def test_build_resume_keys_on_progress_or_the_status_transition_point():
    text = _text("build")
    guard = _section(text, "### 1.2. Branch guard", "### 1.5.")
    assert "at least one `[x]` step under `## Build Progress`" in guard
    assert "reads the plan file itself" in guard
    assert "read in Step 2" not in guard
    # Status flips to in-progress only after every slice is [x]; the guard
    # must not rely on that status alone for a mid-build resume.
    assert "only after every slice is `[x]`" in guard


def test_build_step8_removes_state_with_rm_f_and_keeps_decisions_for_pr():
    text = _text("build")
    assert "rm -f .claude/memory/build-start-<plan-slug>.json" in text
    assert "decisions-<plan-slug>.md` stays for `/pr`" in text


def test_build_behind_origin_is_a_visible_notice_and_confirm_when_interactive():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "print a visible notice" in guard
    assert "ask the user whether to continue" in guard


def test_ship_merged_check_requires_branch_tip_to_differ_from_default():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "git rev-parse <target>" in guard
    assert "git rev-parse origin/<default>" in guard


def test_ship_dirty_check_applies_the_same_ignore_rules():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "under `plans/`" in guard
    assert "under `.claude/memory/`" in guard


def _allows(allowed: str, command: str) -> bool:
    tools = [
        t.strip() for t in allowed.split("allowed-tools:")[1].split("\n")[0].split(",")
    ]
    return "Bash" in tools or f"Bash({command} *)" in tools


def test_build_allowed_tools_permit_every_guard_command():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    commands = _guard_commands(guard)
    assert {"git status", "git switch", "git fetch", "git rev-list"} <= commands
    allowed = _frontmatter("build")
    for command in commands:
        assert _allows(allowed, command), command


def test_build_dirty_baseline_records_content_hashes_and_ignores_plan_and_memory():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "git hash-object -- <path>" in guard
    assert "DELETED" in guard
    start = guard.split("3. Start state.")[1]
    assert "discovered plan file" in start and "`plans/`" in start
    assert "`.claude/memory/`" in start


def test_build_overlap_needs_a_changed_content_hash():
    text = _text("build")
    assert "current `git hash-object -- <path>` differs from the recorded hash" in text
    assert "intersection of `dirty` and the actual" not in text
    assert "unchanged hash" in text


def test_build_guard_failure_names_the_operator_action_for_ignored_files():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "commit, stash, or move" in guard


def test_ship_treats_squash_merged_branches_as_landed_and_fails_safe():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "gh pr list --head <target> --state merged --json number" in guard
    assert "gh errors" in guard
    assert "Bash(gh pr *)" in _frontmatter("ship")


def test_ship_slug_order_is_cut_then_trim_then_fallback():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    slug = guard.split("`<slug>` is")[1].split("\n")[0]
    assert slug.index("cut to 40") < slug.index("trimmed") < slug.index("`untitled`")


def test_fix_checks_whether_the_record_is_already_tracked_first():
    text = _text("fix")
    assert "git ls-files --error-unmatch -- <record-path>" in text
    assert (
        "expected"
        in text.split("git ls-files --error-unmatch -- <record-path>")[1][:900]
    )


def test_build_baseline_uses_per_file_untracked_listing():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "git status --porcelain -z --untracked-files=all" in guard
    assert (
        "git status --porcelain -z --untracked-files=all"
        in _text("build").split("### 1.5.")[0]
    )


def test_build_checkpoint_diff_disables_rename_detection():
    text = _text("build")
    assert text.count("--no-renames") >= 1
    assert "git diff --name-only -z <build-start-sha>" not in text


def test_build_missing_start_file_with_progress_stops_and_asks():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "start file is missing" in guard
    assert "stop and ask the user" in guard.split("start file is missing")[1]


def test_unpushed_commits_stop_names_the_non_interactive_outcome():
    for name, start, end in (
        ("build", "### 1.2. Branch guard", "### 1.5."),
        ("ship", "#### 1c. Branch guard", "### 2. Spec"),
    ):
        guard = _section(_text(name), start, end)
        sentence = guard.split("local commits are unpushed")[1].split("\n")[0]
        assert "BRANCH_GUARD_FAILED" in sentence, name
        assert "non-interactive" in sentence, name


def test_ship_landed_branch_sentence_has_no_typo_and_is_split():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "so ask the user" not in guard.replace("work is done, so ask", "")
    assert "For a landed branch, ask the user" in guard


def test_fix_skips_the_ignore_check_for_a_tracked_unchanged_record():
    text = _text("fix")
    assert (
        "already recorded"
        in text.split("git ls-files --error-unmatch -- <record-path>")[1][:700]
    )
    assert "skip the ignore check" in text


def test_fix_stages_an_edited_tracked_record_and_skips_only_a_fully_clean_one():
    text = _text("fix")
    clean = text.split("git ls-files --error-unmatch -- <record-path>")[1][:900]
    # Unchanged tracked record: both the worktree and the index are clean.
    assert "git diff --quiet -- <record-path>" in clean
    assert "git diff --cached --quiet -- <record-path>" in clean
    assert "both" in clean
    # Edited tracked record: the worktree differs, so `git add` runs first.
    assert "worktree differs" in clean
    assert "run `git add -- <record-path>` first" in clean


def test_ship_dirty_check_lists_untracked_files_individually():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "git status --porcelain -z --untracked-files=all" in guard


def test_ship_landed_branch_has_a_non_interactive_outcome_and_a_known_limit():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    landed = guard.split("For a landed branch")[1].split("5. Target absent")[0]
    assert "non-interactive" in landed
    assert "BRANCH_GUARD_FAILED" in landed
    assert "known limit" in guard.lower()


def test_build_creates_or_truncates_the_decisions_file_to_empty():
    text = _text("build")
    assert "create or truncate the decisions file (write it empty)" in text


def test_pr_says_which_plan_it_uses_for_the_decisions_file():
    text = _text("pr")
    assert "plan whose branch is the current `build/<slug>` branch" in text
    assert "else ask" in text
