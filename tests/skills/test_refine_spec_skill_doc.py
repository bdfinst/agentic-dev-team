"""Text guards for the /refine-spec skill and its references.

These tests read authored prose. They show that a safeguard is documented and
cannot show that the model follows it at run time. One safeguard has a
deterministic backstop elsewhere: the roster lists a required critic with no
result as `not run`.
"""

from __future__ import annotations

import re
import sys

import pytest
from skill_doc_helpers import (
    INVOCATION_RE,
    PLUGIN_ROOT,
    collapsed,
    fenced_blocks,
    flag_listed_in_help,
    frontmatter,
    frontmatter_fields,
    help_text,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "refine-spec"
SKILL = SKILL_DIR / "SKILL.md"
REFERENCES = SKILL_DIR / "references"
REGISTRY = PLUGIN_ROOT / "knowledge" / "skills-registry.md"
CATALOG = PLUGIN_ROOT / "docs" / "skills.md"

sys.path.insert(0, str(SKILL_DIR / "scripts"))

import panel_roster  # type: ignore[import-not-found]

COMMAND = "/refine-spec"
DESCRIPTION_MIN_CHARS = 40
DESCRIPTION_MAX_CHARS = 300
SCRIPTS_DIR = "skills/refine-spec/scripts"
# The part of a script call the `Bash` grant fixes: the interpreter and the
# quoted skill scripts directory.
SCRIPT_PREFIX = f'python3 "${{CLAUDE_PLUGIN_ROOT}}/{SCRIPTS_DIR}/'
# The scripts the steps and references run, in the order the grant lists them.
GRANTED_SCRIPTS = (
    "classify_spec_input",
    "fetch_issue",
    "compose_prompt",
    "detect_gherkin",
    "worktree_diff",
    "validate_findings",
    "render_report",
)

# Tools the command must never hold: an input stays unedited, nothing posts to
# GitHub, and nothing deletes the work directory.
FORBIDDEN_TOOL_PATTERNS = (r"^Edit$", r"^Bash\(gh\b", r"^Bash\(rm\b")


def _read(*parts: str) -> str:
    return collapsed((SKILL_DIR.joinpath(*parts)).read_text(encoding="utf-8"))


def _skill() -> str:
    return _read("SKILL.md")


def _intake() -> str:
    return _read("references", "intake.md")


def _panel() -> str:
    return _read("references", "panel.md")


def _consolidation() -> str:
    return _read("references", "consolidation.md")


def _everything() -> str:
    return f"{_skill()} {_intake()} {_panel()} {_consolidation()}"


def _tools() -> list[str]:
    value = frontmatter_fields(SKILL.read_text(encoding="utf-8"))["allowed-tools"]
    return [part.strip() for part in re.split(r",\s*(?![^()]*\))", value)]


# A safeguard: (name, where it must hold, the phrase that states it).
SAFEGUARDS = [
    (
        "missing Agent tool stops before dispatch",
        _skill,
        r"Without an `Agent` tool, name the missing capability, dispatch nothing, write no report",
    ),
    (
        "classification failure writes nothing",
        _skill,
        r"On exit 2, relay the stderr text and stop\. Dispatch nothing and write no report",
    ),
    (
        "post-load check failure writes nothing",
        _intake,
        r"On exit 2, relay that message and stop\. Dispatch nothing and write no report",
    ),
    (
        "every load is attempted before the check",
        _skill,
        r"Attempt every PDF and every issue, even after one fails",
    ),
    (
        "every load is attempted, per the intake reference",
        _intake,
        r"Attempt every PDF and every issue, even after one fails",
    ),
    (
        "PDFs are read in chunks of at most 20 pages",
        _skill,
        r"Read each PDF in chunks of at most 20 pages",
    ),
    (
        "PDF chunk size in the intake reference",
        _intake,
        r"chunks of at most 20 pages",
    ),
    (
        "the panel line names the panel, skips, count, and duration",
        _skill,
        (
            r"Print one line\. It names the panel, its skips, the dispatch count, "
            r"and that the run can take several minutes"
        ),
    ),
    (
        "snapshots come from worktree_diff.py before and after dispatch",
        _skill,
        r"first worktree snapshot.*worktree_diff\.py.*second snapshot",
    ),
    (
        "a changed path is never reverted",
        _skill,
        r"Never revert a changed path",
    ),
    (
        "every prompt comes from compose_prompt.py",
        _panel,
        r"Compose each prompt with `compose_prompt\.py`\. Never write or edit a prompt by hand",
    ),
    (
        "the work directory is made with mktemp -d in the temp directory",
        _skill,
        r'mktemp -d "\$\{TMPDIR:-/tmp\}/refine-spec-XXXXXX"',
    ),
    (
        "the work directory is never removed",
        _skill,
        r"Never remove the work directory",
    ),
    (
        "the printed summary is shown unchanged",
        _skill,
        r"Show the printed summary to the user unchanged\. .*work-directory path.*Add nothing to it",
    ),
    (
        "a failed render prints the work-directory path",
        _skill,
        r"If rendering fails, print its one-line cause and the path of `D`",
    ),
    (
        "the work directory holds a copy of the spec",
        _skill,
        r"holds a copy of the spec",
    ),
    (
        "never edit an input, post to GitHub, or invoke /plan",
        _skill,
        r"Never edit an input, never post to GitHub, and never invoke `/plan`",
    ),
    (
        "every refusal precedes dispatch and report",
        _skill,
        r"Every refusal happens before any dispatch and before any report",
    ),
    (
        "follow-ups ask the user to re-run",
        _skill,
        r"ask the user to re-run the command",
    ),
    (
        "script paths are quoted",
        _skill,
        r'"\$\{CLAUDE_PLUGIN_ROOT\}/'
        + re.escape(SCRIPTS_DIR)
        + r"/classify_spec_input\.py\"",
    ),
]

CONSOLIDATION_RULES = [
    (
        "every overlap group gets a decision",
        r"Every overlap group gets one decision",
    ),
    ("a merge names its findings in merged_from", r"`merged_from`"),
    ("a kept-separate decision carries a reason", r"`kept_separate`.*and a reason"),
    (
        "a merge never writes finding text",
        r"A merge only names findings\. It never writes new finding text",
    ),
    (
        "a completion gives every content field and changes no citation",
        r"gives every content field of the finding as a completion\. Change no citation",
    ),
    (
        "an undecided group is flagged",
        r"An overlap group with no decision adds the flag `duplicates not reviewed`",
    ),
]


@pytest.mark.parametrize(
    ("reader", "pattern"),
    [(reader, pattern) for _, reader, pattern in SAFEGUARDS],
    ids=[name for name, _, _ in SAFEGUARDS],
)
def test_safeguard_is_documented(reader, pattern: str) -> None:
    assert re.search(pattern, reader()), pattern


@pytest.mark.parametrize(
    "pattern",
    [pattern for _, pattern in CONSOLIDATION_RULES],
    ids=[name for name, _ in CONSOLIDATION_RULES],
)
def test_consolidation_rule_is_documented(pattern: str) -> None:
    assert re.search(pattern, _consolidation()), pattern


def test_frontmatter_makes_the_command_discoverable() -> None:
    fields = frontmatter_fields(SKILL.read_text(encoding="utf-8"))

    assert fields["name"] == "refine-spec"
    assert DESCRIPTION_MIN_CHARS <= len(fields["description"]) <= DESCRIPTION_MAX_CHARS
    assert fields["argument-hint"].strip()
    assert fields["user-invocable"] == "true"
    assert fields["disable-model-invocation"] == "true"


def test_description_is_one_quoted_line() -> None:
    lines = [
        line
        for line in frontmatter(SKILL.read_text(encoding="utf-8")).splitlines()
        if line.startswith("description:")
    ]

    assert len(lines) == 1
    assert lines[0].removeprefix("description:").strip().startswith('"')


def test_registry_row_for_the_command_points_at_an_existing_skill_file() -> None:
    rows = [
        line
        for line in REGISTRY.read_text(encoding="utf-8").splitlines()
        if line.startswith(f"| `{COMMAND}`")
    ]
    assert len(rows) == 1
    assert "`skills/refine-spec/SKILL.md`" in rows[0]
    assert SKILL.is_file()


def test_allowed_tools_grant_no_edit_gh_or_rm() -> None:
    tools = _tools()

    assert tools
    for pattern in FORBIDDEN_TOOL_PATTERNS:
        assert not [tool for tool in tools if re.search(pattern, tool)], pattern


def test_allowed_tools_cover_the_orchestration() -> None:
    assert set(_tools()) == {
        "Read",
        "Write",
        "Agent",
        "Bash("
        + ", ".join(f'{SCRIPT_PREFIX}{name}.py" *' for name in GRANTED_SCRIPTS)
        + ")",
        "Bash(mktemp -d *)",
    }


def test_every_script_invocation_is_covered_by_a_bash_grant() -> None:
    text = SKILL.read_text(encoding="utf-8")
    commands = [
        line.strip()
        for block in fenced_blocks(text, "bash")
        for line in block.splitlines()
        if line.strip()
    ]

    assert commands
    granted = tuple(f'{SCRIPT_PREFIX}{name}.py" ' for name in GRANTED_SCRIPTS)
    for command in commands:
        assert command.startswith((*granted, "mktemp -d ")), (
            f"no grant covers: {command}"
        )


def _script_invocations() -> list[tuple[str, str, tuple[str, ...]]]:
    """`(script path under the plugin root, subcommand, long flags)` for each
    quoted `python3` call in the skill's bash blocks."""
    found = []
    for block in fenced_blocks(SKILL.read_text(encoding="utf-8"), "bash"):
        for line in block.splitlines():
            for script, rest in INVOCATION_RE.findall(line.strip()):
                words = rest.split()
                first = words[0] if words else ""
                subcommand = "" if first.startswith("-") else first
                flags = tuple(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", rest))
                found.append((script, subcommand, flags))
    return found


SCRIPT_INVOCATIONS = _script_invocations()


def _invocation_id(invocation: tuple[str, str, tuple[str, ...]]) -> str:
    script, subcommand, _ = invocation
    return f"{script.rsplit('/', 1)[-1]}-{subcommand or 'nosub'}"


def test_every_python_call_in_the_skill_is_a_quoted_plugin_root_script() -> None:
    text = SKILL.read_text(encoding="utf-8")
    python_calls = [
        line
        for block in fenced_blocks(text, "bash")
        for line in block.splitlines()
        if line.strip().startswith("python3 ")
    ]

    assert python_calls
    assert len(SCRIPT_INVOCATIONS) == len(python_calls)


@pytest.mark.parametrize("invocation", SCRIPT_INVOCATIONS, ids=_invocation_id)
def test_every_script_the_skill_names_exists_and_lists_its_flags(invocation) -> None:
    script, subcommand, flags = invocation

    assert (PLUGIN_ROOT / script).is_file(), script
    assert flags, f"{script} {subcommand} names no flags"
    listed = help_text(script, subcommand)
    missing = [flag for flag in flags if not flag_listed_in_help(flag, listed)]
    assert not missing, f"{script} {subcommand} --help does not list {missing}"


def test_no_text_tells_the_model_to_run_the_command() -> None:
    forbidden = re.compile(
        rf"\b(?:run|invoke|dispatch|call)\s+`?{COMMAND}", re.IGNORECASE
    )

    assert not forbidden.search(_everything())


def test_every_reference_is_linked_from_the_skill() -> None:
    skill = _skill()

    for path in sorted(REFERENCES.glob("*.md")):
        assert f"references/{path.name}" in skill, path.name


def _description() -> str:
    return frontmatter_fields(SKILL.read_text(encoding="utf-8"))["description"]


def _command_row(path) -> str:
    return next(
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith(f"| `{COMMAND}`")
    )


def _catalog_row() -> str:
    return _command_row(CATALOG)


def _registry_row() -> str:
    return _command_row(REGISTRY)


# Each place that describes the command, by the name a failure shows.
DESCRIBING_TEXT = {
    "skill description": _description,
    "catalog row": _catalog_row,
    "registry row": _registry_row,
}
STALE_PHRASES = (
    "Preview:",
    "only plan-review-acceptance",
    "only the acceptance critic",
)


@pytest.mark.parametrize("stale", STALE_PHRASES)
@pytest.mark.parametrize("document", DESCRIBING_TEXT)
def test_command_description_drops_the_one_critic_preview(
    document: str, stale: str
) -> None:
    assert stale not in DESCRIBING_TEXT[document]()


def _panelist_phrase(panelist: str) -> str:
    return panelist.removeprefix("plan-review-")


@pytest.mark.parametrize(
    "phrase",
    [
        *(_panelist_phrase(name) for name in panel_roster.REQUIRED_PANELISTS),
        panel_roster.SECURITY_PANELIST,
        "Gherkin",
    ],
)
@pytest.mark.parametrize("document", DESCRIBING_TEXT)
def test_command_description_names_every_panelist(document: str, phrase: str) -> None:
    assert phrase.lower() in DESCRIBING_TEXT[document]().lower(), phrase


def test_catalog_row_repeats_the_skill_description() -> None:
    assert _description() in _catalog_row()


def test_conditional_decisions_and_gherkin_detection_precede_the_panel_line() -> None:
    skill = _skill()
    decide = "First decide `security-engineer` and run `detect_gherkin.py`"
    print_line = "Print one line. It names the panel"

    assert decide in skill
    assert skill.index(decide) < skill.index(print_line)
    assert re.search(
        r"the line names each skipped panelist and its reason, so both come "
        r"before it\. On exit 2 of `detect_gherkin\.py`.*and stop",
        skill,
    )
