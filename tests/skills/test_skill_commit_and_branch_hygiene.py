"""Skill prose must not tell the agent to commit ignored files, sweep the whole
tree, depend on unstored data, or commit autonomously on the default branch."""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT

SKILLS = PLUGIN_ROOT / "skills"
DECISIONS_PATH = r"\.claude/memory/decisions-<[\w-]+>\.md"


def _text(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text()


def _section(text: str, start: str, end: str) -> str:
    a = text.index(start)
    return text[a : text.index(end, a)]


# /fix closure force-adds only the exact triage record path with git add -f, never a sweep of ignored files.
# contract-pin: fix:d1fb6ad4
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


# /fix verifies the record is staged with git diff --cached and asks the user once before force-adding an ignored record.
# contract-pin: fix:d1fb6ad4
def test_fix_verifies_the_record_is_staged_and_retries_with_force():
    text = _text("fix")
    assert "git diff --cached --quiet -- <record-path>" in text
    assert "git check-ignore -v -- <record-path>" in text
    assert "/.dev-team-reports/*" in text
    assert "ask the user once" in text
    assert "nothing to commit" in text.lower()


# /build and /ship branch guards derive the default branch with git and gh and branch from origin/<default>, so no autonomous commit lands on the default branch.
# contract-pin: fix:d1fb6ad4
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
    assert "`untitled`" in guard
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


# /ship branch guard is skipped only when Step 1a chose monitor.
# contract-pin: command: /ship Step 1c branch guard, a safety gate the model skips only when Step 1a chose monitor
def test_ship_guard_skips_only_when_1a_chose_monitor():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "only when 1a chose `monitor`" in guard


# /build branch guard stops on any dirty path other than the plan file, plans/ and .claude/memory/.
# contract-pin: fix:d1fb6ad4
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


# /build resets the build-start state file on a non-resume entry so stale state is not reused.
# contract-pin: fix:d1fb6ad4
def test_build_resets_start_state_on_a_non_resume_entry_and_records_a_run_marker():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert '"run"' in guard
    assert "Any other entry is a non-resume entry" in guard


# /ship asks the user before reusing a branch already merged into the default branch.
# contract-pin: fix:d1fb6ad4
def test_ship_asks_before_reusing_a_branch_already_merged_into_default():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "git branch --merged origin/<default>" in guard
    assert "ask the user" in guard.split("git branch --merged origin/<default>")[1]


# contract-pin: anchor: ## Build Progress heading and its [x] steps, read by scripts/feature_record.py
def test_build_resume_keys_on_a_checked_step_under_build_progress():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "at least one `[x]` step under `## Build Progress`" in guard


# contract-pin: command: /build Step 8 runs rm -f on the build-start state file; the shell executes it
def test_build_step8_removes_the_state_file_with_rm_f():
    assert "rm -f .claude/memory/build-start-<plan-slug>.json" in _text("build")


# /build prints a notice and asks the user before continuing on a branch behind origin/<default>.
# contract-pin: fix:d1fb6ad4
def test_build_behind_origin_is_a_visible_notice_and_confirm_when_interactive():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "print a visible notice" in guard
    assert "ask the user whether to continue" in guard


# /ship merged-branch check compares the target tip to origin/<default> with git rev-parse.
# contract-pin: fix:d1fb6ad4
def test_ship_merged_check_requires_branch_tip_to_differ_from_default():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "git rev-parse <target>" in guard
    assert "git rev-parse origin/<default>" in guard


# /ship dirty check ignores only paths under plans/ and .claude/memory/.
# contract-pin: fix:d1fb6ad4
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


# /build dirty baseline records git hash-object content hashes and ignores only the plan file, plans/ and .claude/memory/.
# contract-pin: fix:d1fb6ad4
def test_build_dirty_baseline_records_content_hashes_and_ignores_plan_and_memory():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "git hash-object -- <path>" in guard
    assert "DELETED" in guard
    start = guard.split("3. Start state.")[1]
    assert "discovered plan file" in start and "`plans/`" in start
    assert "`.claude/memory/`" in start


# /build overlap check escalates only when the git hash-object content hash differs from the recorded one.
# contract-pin: fix:d1fb6ad4
def test_build_overlap_needs_a_changed_content_hash():
    text = _text("build")
    assert "current `git hash-object -- <path>` differs from the recorded hash" in text
    assert "intersection of `dirty` and the actual" not in text
    assert "unchanged hash" in text


# /ship uses gh pr list --state merged to detect a squash-merged branch and fails safe when gh errors.
# contract-pin: fix:d1fb6ad4
def test_ship_treats_squash_merged_branches_as_landed_and_fails_safe():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "gh pr list --head <target> --state merged --json number" in guard
    assert "gh errors" in guard
    assert "Bash(gh pr *)" in _frontmatter("ship")


def test_ship_slug_order_is_cut_then_trim_then_fallback():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    slug = guard.split("`<slug>` is")[1].split("\n")[0]
    assert slug.index("cut to 40") < slug.index("trimmed") < slug.index("`untitled`")


# /fix checks git ls-files --error-unmatch for the triage record before the ignore check.
# contract-pin: command: git ls-files --error-unmatch -- <record-path>, the tracked-record check /fix runs before its ignore check
def test_fix_names_the_git_ls_files_error_unmatch_tracked_check():
    assert "git ls-files --error-unmatch -- <record-path>" in _text("fix")


# /build baseline lists untracked files individually with git status --porcelain -z --untracked-files=all.
# contract-pin: fix:d1fb6ad4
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


# /build stops and asks the user when the start file is missing but build progress exists.
# contract-pin: fix:d1fb6ad4
def test_build_missing_start_file_with_progress_stops_and_asks():
    guard = _section(_text("build"), "### 1.2. Branch guard", "### 1.5.")
    assert "start file is missing" in guard
    assert "stop and ask the user" in guard.split("start file is missing")[1]


# /build and /ship stop on unpushed commits and name the non-interactive BRANCH_GUARD_FAILED outcome.
# contract-pin: fix:d1fb6ad4
def test_unpushed_commits_stop_names_the_non_interactive_outcome():
    for name, start, end in (
        ("build", "### 1.2. Branch guard", "### 1.5."),
        ("ship", "#### 1c. Branch guard", "### 2. Spec"),
    ):
        guard = _section(_text(name), start, end)
        sentence = guard.split("local commits are unpushed")[1].split("\n")[0]
        assert "BRANCH_GUARD_FAILED" in sentence, name
        assert "non-interactive" in sentence, name


# /fix stages an edited tracked triage record with git add and skips only a record clean in both worktree and index.
# contract-pin: fix:d1fb6ad4
def test_fix_stages_an_edited_tracked_record_and_skips_only_a_fully_clean_one():
    text = _text("fix")
    clean = text.split("git ls-files --error-unmatch -- <record-path>")[1][:900]
    assert "git diff --quiet -- <record-path>" in clean
    assert "git diff --cached --quiet -- <record-path>" in clean
    assert "run `git add -- <record-path>` first" in clean


# /ship dirty check lists untracked files individually with git status --porcelain -z --untracked-files=all.
# contract-pin: fix:d1fb6ad4
def test_ship_dirty_check_lists_untracked_files_individually():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    assert "git status --porcelain -z --untracked-files=all" in guard


# /ship stops with BRANCH_GUARD_FAILED when a landed branch is found and no user can be asked.
# contract-pin: command: BRANCH_GUARD_FAILED, the outcome /ship stops with when a landed branch is found and no user can be asked
def test_ship_landed_branch_names_non_interactive_and_branch_guard_failed():
    guard = _section(_text("ship"), "#### 1c. Branch guard", "### 2. Spec")
    landed = guard.split("For a landed branch")[1].split("5. Target absent")[0]
    assert "non-interactive" in landed
    assert "BRANCH_GUARD_FAILED" in landed


def test_pr_reads_only_decisions_file_paths_that_build_names():
    named_by_pr = set(re.findall(DECISIONS_PATH, _text("pr")))
    named_by_build = set(re.findall(DECISIONS_PATH, _text("build")))
    assert named_by_pr
    assert named_by_pr <= named_by_build


# contract-pin: schema-field: "## Step <N>" section headings of the decisions file that /build writes and /pr reads
def test_build_decisions_file_uses_step_section_headings():
    assert "## Step <N>" in _text("build")


# contract-pin: path: build/<slug> branch name that /build creates and /pr uses to find the plan whose decisions file to read
def test_pr_finds_the_plan_from_the_build_branch_name():
    assert "`build/<slug>`" in _text("pr")
