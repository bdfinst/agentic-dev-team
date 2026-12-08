"""Content pins for skills/lane/SKILL.md (issue #2274, Slice 4).

The lane skill is prose over a real tool, so the pins that matter are the ones
that tie the prose to the tool: the refusal table is checked against
`lane_core.REFUSALS`, the Arguments table and the examples against the real
argparse parser, and the output labels and exit codes against the tool's own
constants. Wording pins cover the flow and the facts a reader acts on.
"""

from __future__ import annotations

import argparse
import re
import shlex
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import PLUGIN_ROOT, frontmatter, section

SCRIPTS_DIR = PLUGIN_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import lane
import lane_core
from lane_core import REFUSALS

LANE_SKILL = PLUGIN_ROOT / "skills" / "lane" / "SKILL.md"
LANE_COMMAND = '"${CLAUDE_PLUGIN_ROOT}/scripts/lane.py"'
TABLE_ROW = re.compile(r"^\|\s*`(?P<what>[^`]+)`\s*\|")
FLAG = re.compile(r"--[a-z][a-z-]*")
HEX_40 = "a" * 40
REGISTRY = PLUGIN_ROOT / "knowledge" / "agent-registry.md"
SKILLS_CATALOG = PLUGIN_ROOT / "docs" / "skills.md"

#: The exact tool grant. `git *` would pre-approve `git push`, which the skill
#: forbids. `git fetch` is granted without `*`: with arguments, `--upload-pack`
#: runs a command, and `git status *` and `git log *` take `--output=<file>`, so
#: the skill tells the reader to inspect with git (a normal prompt) instead.
EXPECTED_GRANT = [
    "Read",
    f"Bash(python3 {LANE_COMMAND} *)",
    "Bash(git fetch)",
]


@pytest.fixture(scope="module")
def lane_text() -> str:
    return LANE_SKILL.read_text()


@pytest.fixture(scope="module")
def refusal_table_whats(lane_text: str) -> list[str]:
    refusals = section(lane_text, r"^## Refusals$", boundary_pattern=r"^## ")
    return [
        match["what"]
        for line in refusals.splitlines()
        if (match := TABLE_ROW.match(line))
    ]


def step(text: str, number: int) -> str:
    return section(text, rf"^### {number}\. ", boundary_pattern=r"^(### |## )")


def constraints(text: str) -> str:
    return section(text, r"^## Constraints$", boundary_pattern=r"^## ")


def command_flags(name: str) -> set[str]:
    """The `--flags` of one command, read from its own parser's usage line.

    `format_help()` is argparse's public rendering; the usage block ends at the
    first blank line, before any help text that could mention another flag.
    """
    parser = argparse.ArgumentParser(prog=f"lane.py {name}")
    lane.COMMANDS[name].configure(parser)
    usage = parser.format_help().split("\n\n")[0]
    return set(FLAG.findall(usage)) - {"--help"}


def arguments_rows(text: str) -> dict[str, str]:
    """`{command: arguments cell}` from the Arguments table."""
    arguments = section(text, r"^## Arguments$", boundary_pattern=r"^## Steps$")
    return {
        match["what"]: line
        for line in arguments.splitlines()
        if (match := TABLE_ROW.match(line))
    }


# --- frontmatter --------------------------------------------------------------


def test_frontmatter_names_a_user_invocable_worker(lane_text: str) -> None:
    head = frontmatter(lane_text)
    assert re.search(r"^name: lane$", head, re.MULTILINE)
    assert re.search(r"^role: worker$", head, re.MULTILINE)
    assert re.search(r"^user-invocable: true$", head, re.MULTILINE)


def test_allowed_tools_is_the_exact_grant(lane_text: str) -> None:
    grant = re.search(r"^allowed-tools: (.*)$", frontmatter(lane_text), re.MULTILINE)
    assert grant is not None
    assert re.split(r",\s*(?![^(]*\))", grant[1]) == EXPECTED_GRANT


@pytest.mark.parametrize(
    "forbidden",
    [
        "Bash(*)",
        "Bash(git *)",
        "Bash(git fetch *)",
        "Bash(git status *)",
        "Bash(git log *)",
        "git push",
        "Write",
        "Edit",
        "Bash,",
    ],
)
def test_allowed_tools_grants_no_broad_or_writing_tool(
    lane_text: str, forbidden: str
) -> None:
    grant = re.search(r"^allowed-tools: (.*)$", frontmatter(lane_text), re.MULTILINE)
    assert grant is not None
    assert forbidden not in f"{grant[1]},"


def test_argument_hint_names_every_command_and_flag_of_the_tool(
    lane_text: str,
) -> None:
    hint = re.search(r'^argument-hint: "(.*)"$', frontmatter(lane_text), re.MULTILINE)
    assert hint is not None
    assert set(FLAG.findall(hint[1])) == set().union(
        *(command_flags(name) for name in lane.COMMANDS)
    )
    assert all(name in hint[1] for name in lane.COMMANDS)


def test_description_has_no_colon(lane_text: str) -> None:
    description = re.search(
        r"^description: (.*)$", frontmatter(lane_text), re.MULTILINE
    )
    assert description is not None
    assert ":" not in description[1]


# contract-pin: schema-field: body "Role:" line, read by hooks/eval_compliance_check.py
def test_body_declares_the_worker_role_after_the_h1(lane_text: str) -> None:
    assert re.search(r"^# Lane\n\nRole: worker\.", lane_text, re.MULTILINE)


# --- commands, flags and examples ---------------------------------------------


def test_the_skill_documents_exactly_the_tools_commands(lane_text: str) -> None:
    shown = set(re.findall(rf"python3 {re.escape(LANE_COMMAND)} (\w+)", lane_text))
    assert shown == set(lane.COMMANDS)


def test_arguments_table_has_a_row_per_command(lane_text: str) -> None:
    assert set(arguments_rows(lane_text)) == set(lane.COMMANDS)


@pytest.mark.parametrize("name", sorted(lane.COMMANDS))
def test_arguments_row_flags_equal_the_commands_own_flags(
    lane_text: str, name: str
) -> None:
    assert set(FLAG.findall(arguments_rows(lane_text)[name])) == command_flags(name)


def example_argv(text: str, name: str) -> list[str]:
    """The argv of the first fenced `lane.py <name>` example, placeholders filled."""
    joined = re.sub(r"\\\n\s*", " ", text)
    line = next(
        line.strip()
        for line in joined.splitlines()
        if line.strip().startswith(f"python3 {LANE_COMMAND} {name}")
    )
    for placeholder, value in (
        ("<name>", "work"),
        ("<expected-trunk>", HEX_40),
        ("<expected-tree>", HEX_40),
    ):
        line = line.replace(placeholder, value)
    return shlex.split(line)[2:]


@pytest.mark.parametrize("name", sorted(lane.COMMANDS))
def test_each_example_is_accepted_by_the_real_parser(lane_text: str, name: str) -> None:
    args = lane.build_parser().parse_args(example_argv(lane_text, name))
    assert args.command == name


def test_the_integrate_example_carries_both_identities(lane_text: str) -> None:
    args = lane.build_parser().parse_args(example_argv(lane_text, "integrate"))
    assert (args.expected_trunk, args.expected_tree) == (HEX_40, HEX_40)


def test_documented_exit_codes_equal_the_tools_constants(lane_text: str) -> None:
    ok, refused, usage = (
        lane_core.EXIT_OK,
        lane_core.EXIT_REFUSED,
        lane_core.EXIT_USAGE,
    )
    shown = re.search(
        r"Exit codes: (\d+) success, (\d+) refusal, (\d+) usage error\.", lane_text
    )
    assert shown is not None
    assert tuple(int(code) for code in shown.groups()) == (ok, refused, usage)


# --- flow ---------------------------------------------------------------------


def test_the_flow_lists_the_steps_in_order(lane_text: str) -> None:
    flow = re.search(
        r"The flow in a repository without PRs:\n\n((?:\d\. .*\n)+)", lane_text
    )
    assert flow is not None
    steps = flow[1].splitlines()
    markers = [
        "`open`",
        "Work",
        "`git fetch`",
        "`compose`",
        "Run the tests on the composed tree",
        "`/code-review --since <trunk>` inside the lane",
        "`integrate`",
    ]
    assert len(steps) == len(markers)
    for line, marker in zip(steps, markers, strict=True):
        assert marker in line


def test_open_documents_the_tools_default_path_infix_and_printed_labels(
    lane_text: str,
) -> None:
    opened = step(lane_text, 1)
    infix = re.search(r"`<checkout>(-[a-z]+-)<name>`", opened)
    assert infix is not None
    assert infix[1] == lane.LANE_DIR_INFIX
    printed = re.search(r"It prints `(\w+):` and `(\w+):`\.", opened)
    assert printed is not None
    source = Path(lane.__file__).read_text()
    assert [label for label in printed.groups() if f'f"{label}: {{' not in source] == []


def test_compose_documents_the_five_lines_it_prints_in_order(
    lane_text: str,
) -> None:
    expected = [
        flag.removeprefix("--")
        for flag in (lane.EXPECTED_TRUNK_FLAG, lane.EXPECTED_TREE_FLAG)
    ]
    printed = re.search(r"It prints five lines: (.*?)\. ", step(lane_text, 2))
    assert printed is not None
    labels = re.findall(r"`([\w-]+):`", printed[1])
    assert labels == ["lane", lane.KEY_TRUNK, *expected, "next"]


def test_the_next_line_is_run_through_a_lane_script_that_exists(
    lane_text: str,
) -> None:
    scripts = re.findall(
        r'Run it as `python3 "\$\{CLAUDE_PLUGIN_ROOT\}/(scripts/lane\.py)"',
        step(lane_text, 3),
    )
    assert scripts
    assert [path for path in scripts if not (PLUGIN_ROOT / path).is_file()] == []


def test_the_trunk_flag_integrate_shares_with_compose_is_a_flag_of_both(
    lane_text: str,
) -> None:
    named = re.findall(
        r"with the same `(--[a-z-]+)` that you gave to `compose`", step(lane_text, 3)
    )
    assert named
    shared = command_flags("compose") & command_flags("integrate")
    assert [flag for flag in named if flag not in shared] == []


# contract-pin: command: /lane Step 3 tells the model to run the tests itself because lane.py integrate runs none
def test_the_tests_run_on_the_composed_tree_because_integrate_runs_none(
    lane_text: str,
) -> None:
    assert "5. Run the tests on the composed tree. `integrate` runs none." in step(
        lane_text, 3
    )


def test_integrate_runs_all_the_checks_and_reports_each_failing_one(
    lane_text: str,
) -> None:
    assert len(lane.CHECKS) == 6
    assert "`integrate` runs all six checks and reports each failing one." in step(
        lane_text, 3
    )


def test_integrate_names_the_git_failure_block_the_tool_prints(lane_text: str) -> None:
    named = re.search(r"a missing block after a `([^`]+)` block", step(lane_text, 3))
    assert named is not None
    assert named[1] == lane_core.WHAT_GIT_COMMAND_FAILED


@pytest.mark.parametrize(
    "fact",
    [
        "Removes the lane worktree",
        "Deletes the lane branch",
        "git branch <lane> <former-head>",
        f"`{lane.PUSHED_NOTHING_LINE}`",
        *(
            f"`{key}:`"
            for key in (
                lane.KEY_TRUNK,
                lane.KEY_FORMER_HEAD,
                lane.KEY_NOW_AT,
                lane.KEY_CONTINUE_IN,
                lane.KEY_RECOVER,
            )
        ),
    ],
)
def test_integrate_states_what_it_removes_and_prints(lane_text: str, fact: str) -> None:
    assert fact in step(lane_text, 3)


def test_the_pr_repository_flow_names_a_tool_command_and_two_shipped_skills(
    lane_text: str,
) -> None:
    flow = re.search(r"`(compose)`, `/([\w-]+)`, then `/([\w-]+)`", step(lane_text, 4))
    assert flow is not None
    assert flow[1] in lane.COMMANDS
    missing = [
        name
        for name in (flow[2], flow[3])
        if not (PLUGIN_ROOT / "skills" / name / "SKILL.md").is_file()
    ]
    assert missing == []


def test_compose_pr_next_line_documented_equals_the_tools_text(lane_text: str) -> None:
    shown = re.search(r"prints `next: ([^`]+)`", step(lane_text, 4))
    assert shown is not None
    assert shown[1] == lane.PR_NEXT_STEP


def test_integrate_refuses_a_pr_repository(lane_text: str) -> None:
    assert "`integrate` refuses with `PR repository`." in step(lane_text, 4)
    assert lane_core.WHAT_PR_REPOSITORY == "PR repository"


@pytest.mark.parametrize(
    "claim",
    [
        "To land locally anyway, pass `--local-trunk` to `integrate`.",
        "`open` ignores the origin.",
        (
            "`compose` reads it only to choose its `next:` line and never refuses "
            "because of a GitHub origin (`compose` has no `--local-trunk`)."
        ),
    ],
)
def test_origin_handling_is_stated_per_command(lane_text: str, claim: str) -> None:
    assert claim in step(lane_text, 4)


def test_only_integrate_takes_the_local_trunk_flag() -> None:
    assert "--local-trunk" not in command_flags("compose")
    assert "--local-trunk" in command_flags("integrate")


@pytest.mark.parametrize(
    "bullet",
    [
        (
            "- Do not push. `integrate` never pushes; it changes local refs and removes "
            "the lane worktree (deleting every ignored file in it). The human runs "
            "`git push` if wanted."
        ),
        "- Do not bypass git hooks, force anything, or edit the refusal text.",
        "- Do not retry a failed command in a loop.",
        (
            "- Do not run `integrate` in a repository whose `origin` is on GitHub unless "
            "the human asks for `--local-trunk`. Use `/pr` instead."
        ),
    ],
)
def test_constraints_state_the_prohibition(lane_text: str, bullet: str) -> None:
    assert bullet in constraints(lane_text)


# --- partial failure ----------------------------------------------------------


def test_partial_failure_documents_the_tools_done_remaining_and_recover_lines(
    lane_text: str,
) -> None:
    bullets = re.findall(r"^- `([\w-]+):`", step(lane_text, 5), re.MULTILINE)
    assert bullets == [lane.KEY_DONE, lane.KEY_REMAINING, lane.KEY_RECOVER]


# contract-pin: command: safety gate in /lane Step 5; after a partial integrate failure the model must not re-run integrate
def test_partial_failure_says_rerunning_integrate_is_not_the_fix(
    lane_text: str,
) -> None:
    assert "Re-running `integrate` is not the fix." in step(lane_text, 5)


# contract-pin: command: safety gate in /lane Step 5; when the failed step cannot be repeated by hand the model follows how: and inspects trunk with git first
def test_partial_failure_inspects_trunk_with_git_before_any_other_action(
    lane_text: str,
) -> None:
    assert (
        "Follow `how:`, and inspect the trunk branch with git before any other action."
    ) in step(lane_text, 5)


# --- refusals -----------------------------------------------------------------


def test_refusal_table_whats_equal_the_tools_refusals(
    refusal_table_whats: list[str],
) -> None:
    assert sorted(refusal_table_whats) == sorted(REFUSALS)


def test_refusal_table_rows_have_a_cause_and_a_fix(lane_text: str) -> None:
    rows = [
        line
        for line in section(
            lane_text, r"^## Refusals$", boundary_pattern=r"^## "
        ).splitlines()
        if TABLE_ROW.match(line)
    ]
    assert rows
    for row in rows:
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        assert len(cells) == 3
        assert all(cells)


@pytest.mark.parametrize(
    ("what", "claim"),
    [
        (
            lane_core.WHAT_TREE_MISMATCH,
            (
                "For the tree, `why:` shows `expected:` and `live:`. When the lane HEAD "
                "moved, it shows `checked:` and `live:`."
            ),
        ),
        (
            lane_core.WHAT_TRUNK_CANNOT_FAST_FORWARD,
            (
                "When the branch is not an ancestor, run `compose`, then "
                "`/code-review --since <trunk>` in the lane, and pass the new identities."
            ),
        ),
        (
            lane_core.WHAT_TRUNK_CANNOT_FAST_FORWARD,
            (
                "or its worktree switched to another branch. `why:` names which. | "
                "Follow `how:`: pass `--trunk <branch>`, check out the branch, clean its "
                "worktree, or switch it back to the trunk branch."
            ),
        ),
        (
            lane_core.WHAT_LANE_HAS_UNCOMMITTED_CHANGES,
            "conclude it with `git commit` or abort it with `git merge --abort`.",
        ),
        (
            lane_core.WHAT_INTEGRATE_STEP_FAILED,
            (
                "If none are printed, follow `how:` and inspect the trunk branch with git "
                "first. Do not re-run `integrate`."
            ),
        ),
    ],
)
def test_refusal_row_states_the_fix_the_tool_prints(
    lane_text: str, what: str, claim: str
) -> None:
    row = next(
        line
        for line in lane_text.splitlines()
        if (match := TABLE_ROW.match(line)) and match["what"] == what
    )
    assert claim in row


# --- registration -------------------------------------------------------------


def test_the_skill_is_registered_in_the_agent_registry() -> None:
    row = next(
        line
        for line in REGISTRY.read_text().splitlines()
        if line.startswith("| Lane |")
    )
    assert "`skills/lane/SKILL.md`" in row
    assert "Software Engineer" not in row


def test_the_skill_is_listed_in_the_catalog_with_its_options() -> None:
    row = next(
        line
        for line in SKILLS_CATALOG.read_text().splitlines()
        if line.startswith("| `/lane` |")
    )
    options = row.split(" | ")[1]
    assert options.strip() not in ("", "no flags — run directly")
    assert "lane/SKILL.md" in row


# --- branch-workflow: lanes versus /pr (Step 4.2) ------------------------------

BRANCH_WORKFLOW = PLUGIN_ROOT / "skills" / "branch-workflow" / "SKILL.md"
LANES_HEADING = "## Lanes versus pull requests"
#: Option 1 as it read before the lanes pointer was appended (`aa62e1f`).
OPTION_1_ORIGINAL = (
    "1. **Merge locally** — Integrate feature branch into base, run tests on "
    'merged result, delete feature branch, then call `ExitWorktree(action="remove")`'
)


@pytest.fixture(scope="module")
def branch_workflow_text() -> str:
    return BRANCH_WORKFLOW.read_text()


def lanes_section(text: str) -> str:
    return section(text, rf"^{re.escape(LANES_HEADING)}$", boundary_pattern=r"^## ")


def heading_anchor(heading: str) -> str:
    """GitHub's anchor for a heading: lowercase, punctuation dropped, spaces to `-`."""
    words = re.sub(r"[^a-z0-9 -]", "", heading.removeprefix("## ").lower())
    return words.replace(" ", "-")


def test_branch_workflow_has_the_pinned_heading_once(
    branch_workflow_text: str,
) -> None:
    assert branch_workflow_text.count(f"\n{LANES_HEADING}\n") == 1


@pytest.mark.parametrize(
    "claim",
    [
        "Use a lane for repositories without PRs.",
        (
            "`lane integrate` fast-forwards local trunk only when the reviewed tree, "
            "the review gate, and the trunk commit still match."
        ),
        "It removes the lane worktree and branch, and it never pushes.",
        "Use `/pr` for GitHub repositories.",
        "`lane integrate` refuses when `origin` is on GitHub.",
        "To integrate locally anyway, pass `--local-trunk`.",
    ],
)
def test_lanes_section_states_the_claim(branch_workflow_text: str, claim: str) -> None:
    assert claim in lanes_section(branch_workflow_text)


def options_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if re.match(r"[1-4]\. \*\*", line)]


def test_option_1_keeps_its_original_sentence_verbatim(
    branch_workflow_text: str,
) -> None:
    (line,) = [
        line for line in options_lines(branch_workflow_text) if line.startswith("1. ")
    ]
    assert line.startswith(OPTION_1_ORIGINAL)


def test_option_1_points_to_lane_integrate_at_the_lanes_section(
    branch_workflow_text: str,
) -> None:
    line = next(
        line for line in options_lines(branch_workflow_text) if line.startswith("1. ")
    )
    assert "`lane integrate`" in line
    assert f"(#{heading_anchor(LANES_HEADING)})" in line


def test_the_lanes_link_resolves_to_the_lane_skill(branch_workflow_text: str) -> None:
    link = re.search(r"\[`/lane`\]\(([^)]+)\)", lanes_section(branch_workflow_text))
    assert link is not None
    assert (BRANCH_WORKFLOW.parent / link[1]).resolve() == LANE_SKILL
