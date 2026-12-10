"""The tool-choice procedure of the contract-testing skill: what a run prints for
the tool of each REST test type (`references/rest/tool-choice.md`).

Provenance. The transcripts under `fixtures/contract_testing/tool-choice/` are
not recordings of a live model run. Each one was written by following the
output section of tool-choice.md for one stack, with the roles on its first
line (`given roles:`) as the input. A change to one is a new transcript, never
a fix to make a test pass.

Expected output is never copied into a test. `expected_output` derives it from
the parsed `tool-stacks.md` section, the REST profile's test types and the
checklist sides, so a changed pin, tool or mark fails the transcript until it
is rewritten. Seeded-bad copies of one transcript show that each rule can fail.

No test starts a tool or a container."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    all_fenced_blocks,
    h2_section,
    headings_outside_code,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from checklist_parser import load_checklist

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
REFERENCES = SKILL_DIR / "references"
SKILL_TEXT = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
STACKS_TEXT = (REFERENCES / "tool-stacks.md").read_text(encoding="utf-8")
DETECTION_TEXT = (REFERENCES / "tool-detection.md").read_text(encoding="utf-8")
REST_PROFILE_TEXT = (REFERENCES / "profiles" / "rest.md").read_text(encoding="utf-8")
PROCEDURE_FILE = REFERENCES / "rest" / "tool-choice.md"
TRANSCRIPTS = Path(__file__).parent / "fixtures" / "contract_testing" / "tool-choice"

NEUTRAL_STACK = "cli"
NOT_FOUND = "not found"
NOT_A_STACK_SECTION = "How to read a section"
SUGGESTED = "suggested"
CHECK = re.compile(r"^\$ command -v (\S+) -> (.+)$")
INSTALL_LINE = re.compile(r"^- (\S+): (.+)$")
CHECKLIST_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
TABLE_COLUMNS = ["Test type", "Tool", "Pin", "Mark"]


# --- what the sources say -------------------------------------------------


def stack_sections() -> dict[str, list[dict[str, str]]]:
    """The rows of each stack section of tool-stacks.md, by stack key."""
    return {
        name: table_rows(h2_section(STACKS_TEXT, name))
        for name in headings_outside_code(STACKS_TEXT, 2)
        if name != NOT_A_STACK_SECTION
    }


def detection_keys() -> list[str]:
    """The stack keys of the stack-detection table, plus the neutral stack."""
    rows = table_rows(h2_section(DETECTION_TEXT, "Stack detection"))
    return [row["Key"].strip("`") for row in rows] + [NEUTRAL_STACK]


def type_sides() -> dict[str, set[str]]:
    """The checklist sides that each test type of the REST profile cites. A side
    `both` is left out: it decides no test type."""
    side_of = {item.name: item.side for item in load_checklist()}
    sides = {}
    for row in table_rows(h2_section(REST_PROFILE_TEXT, "Test types")):
        names = CHECKLIST_LINK.findall(row["Checklist items"])
        sides[row["Test type"]] = {side_of[n] for n in names} - {"both"}
    return sides


def expected_output(stack: str, roles: set[str], present: set[str]) -> dict:
    """What a run prints for `stack` and the confirmed `roles`, when the tools in
    `present` are on the PATH. Read from the sources, never from a transcript."""
    sections = stack_sections()
    used = stack if stack in sections else NEUTRAL_STACK
    sides = type_sides()
    suggested = [r for r in sections[used] if r["Role"] == SUGGESTED]
    chosen = [r for r in suggested if sides[r["Test type"]] & roles]
    tools = list(dict.fromkeys(r["Tool"] for r in chosen))
    install = {r["Tool"]: r["Install"] for r in chosen}
    return {
        "tool stack": used,
        "checked": tools,
        "table": [[r[column] for column in TABLE_COLUMNS] for r in chosen],
        "install": [(t, install[t]) for t in tools if t not in present],
    }


# --- what a transcript shows ----------------------------------------------


def header(text: str, name: str) -> str:
    prefix = f"{name}: "
    lines = [ln[len(prefix) :] for ln in text.splitlines() if ln.startswith(prefix)]
    assert len(lines) == 1, f"{len(lines)} lines start with {prefix!r}"
    return lines[0]


def transcript_problems(text: str) -> list[str]:
    """Why `text` is not what the procedure prints. Empty when the transcript
    names the right tool stack, checks each tool once, runs nothing else, prints
    the suggested tool of each applicable type with its pin and mark, and prints
    one install command for each missing tool."""
    roles = set(header(text, "given roles").split(", "))
    runs = [ln for ln in text.splitlines() if ln.startswith("$ ")]
    checks = [m.groups() for m in map(CHECK.match, runs) if m]
    problems = [
        f"ran {ln!r}, not a presence check" for ln in runs if not CHECK.match(ln)
    ]
    present = {tool for tool, result in checks if result != NOT_FOUND}
    expected = expected_output(header(text, "stack"), roles, present)
    if header(text, "tool stack") != expected["tool stack"]:
        problems.append(f"tool stack is {header(text, 'tool stack')!r}")
    if sorted(t for t, _ in checks) != sorted(expected["checked"]):
        problems.append(f"checked {[t for t, _ in checks]}")
    table = [[row[c] for c in TABLE_COLUMNS] for row in table_rows(text)]
    if table != expected["table"]:
        problems.append(f"table is {table}, expected {expected['table']}")
    printed = [m.groups() for m in map(INSTALL_LINE.match, text.splitlines()) if m]
    if printed != expected["install"]:
        problems.append(f"install lines are {printed}, expected {expected['install']}")
    return problems


def good(stack: str) -> str:
    return (TRANSCRIPTS / f"{stack}.txt").read_text(encoding="utf-8")


def lines_where(text: str, predicate) -> list[int]:
    return [i for i, ln in enumerate(text.splitlines()) if predicate(ln)]


def edit_line(text: str, index: int, edit) -> str:
    lines = text.splitlines()
    lines[index] = edit(lines[index])
    return "\n".join(lines) + "\n"


def drop_line(text: str, index: int) -> str:
    lines = text.splitlines()
    del lines[index]
    return "\n".join(lines) + "\n"


def add_line(text: str, index: int, line: str) -> str:
    lines = text.splitlines()
    lines.insert(index, line)
    return "\n".join(lines) + "\n"


def table_line(text: str, row: int) -> int:
    """Index of the line of data row `row` of the printed table."""
    return lines_where(text, lambda ln: ln.startswith("|"))[2 + row]


def install_line(text: str, nth: int = 0) -> int:
    return lines_where(text, lambda ln: bool(INSTALL_LINE.match(ln)))[nth]


def check_line(text: str, present: bool) -> int:
    def matches(ln: str) -> bool:
        m = CHECK.match(ln)
        return bool(m) and (m.group(2) != NOT_FOUND) == present

    return lines_where(text, matches)[0]


# --- the recorded transcripts ---------------------------------------------


def test_one_transcript_exists_for_each_detection_key_and_the_neutral_stack():
    on_disk = {path.stem for path in TRANSCRIPTS.glob("*.txt")}
    assert on_disk == set(detection_keys())


@pytest.mark.parametrize("stack", sorted(detection_keys()))
def test_each_transcript_prints_the_tools_the_stack_section_suggests(stack):
    assert transcript_problems(good(stack)) == []


def test_a_stack_with_no_section_prints_the_neutral_stack():
    without_section = set(detection_keys()) - set(stack_sections())
    assert without_section
    for key in sorted(without_section):
        text = good(key)
        assert header(text, "stack") == key
        assert header(text, "tool stack") == NEUTRAL_STACK


def test_a_tool_that_two_test_types_use_has_one_install_command():
    text = good(NEUTRAL_STACK)
    shared = [t for t, n in count_tools(text).items() if n > 1]
    assert shared
    printed = [m.group(1) for m in map(INSTALL_LINE.match, text.splitlines()) if m]
    assert [printed.count(tool) for tool in shared] == [1] * len(shared)


def count_tools(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in table_rows(text):
        counts[row["Tool"]] = counts.get(row["Tool"], 0) + 1
    return counts


def test_a_tool_on_the_path_prints_no_install_command():
    text = good("node")
    present = [
        m.group(1)
        for m in map(CHECK.match, text.splitlines())
        if m and m.group(2) != NOT_FOUND
    ]
    printed = [m.group(1) for m in map(INSTALL_LINE.match, text.splitlines()) if m]
    assert present
    assert set(present).isdisjoint(printed)


def test_a_role_limits_the_printed_test_types_to_that_role():
    consumer_types = {
        r[0] for r in expected_output("cli", {"consumer"}, set())["table"]
    }
    provider_types = {
        r[0] for r in expected_output("cli", {"provider"}, set())["table"]
    }
    both_types = {
        r[0] for r in expected_output("cli", {"consumer", "provider"}, set())["table"]
    }
    assert consumer_types and provider_types
    assert consumer_types != provider_types
    assert both_types == consumer_types | provider_types


# --- seeded-bad copies: each rule must be able to fail ---------------------

SEEDED_BAD = {
    "a tool that the section does not suggest": (
        "node",
        lambda t: edit_line(
            t, table_line(t, 0), lambda ln: ln.replace(ln.split("|")[2], " other-tool ")
        ),
        "table is",
    ),
    "a pin that the section does not hold": (
        "node",
        lambda t: edit_line(
            t, table_line(t, 0), lambda ln: ln.replace(ln.split("|")[3], " 0.0.0 ")
        ),
        "table is",
    ),
    "a mark that the section does not hold": (
        "node",
        lambda t: edit_line(
            t, table_line(t, 0), lambda ln: ln.replace("verified", "unverified")
        ),
        "table is",
    ),
    "an applicable test type left out": (
        "node",
        lambda t: drop_line(t, table_line(t, 0)),
        "table is",
    ),
    "a test type the roles do not need": (
        "dotnet",
        lambda t: add_line(
            t,
            table_line(t, 0) + 1,
            "| Provider fuzzing | schemathesis | 4.35.3 | verified |",
        ),
        "table is",
    ),
    "a tool section for a stack that has none": (
        "go",
        lambda t: t.replace("tool stack: cli", "tool stack: go"),
        "tool stack is",
    ),
    "an install command printed twice": (
        "cli",
        lambda t: add_line(t, install_line(t), t.splitlines()[install_line(t)]),
        "install lines are",
    ),
    "a missing tool with no install command": (
        "cli",
        lambda t: drop_line(t, install_line(t)),
        "install lines are",
    ),
    "an install command for a tool on the path": (
        "node",
        lambda t: add_line(t, install_line(t), "- spectral: `npm install spectral`"),
        "install lines are",
    ),
    "an install command that differs from the section": (
        "cli",
        lambda t: edit_line(
            t, install_line(t), lambda ln: ln.replace("docker pull", "docker run")
        ),
        "install lines are",
    ),
    "an install command that a run executed": (
        "node",
        lambda t: add_line(
            t,
            check_line(t, present=False),
            "$ npm install --save-exact @stoplight/spectral-cli@6.17.1 -> added 1 package",
        ),
        "not a presence check",
    ),
    "a tool that a run never checked": (
        "node",
        lambda t: drop_line(t, check_line(t, present=False)),
        "checked",
    ),
}


@pytest.mark.parametrize("case", sorted(SEEDED_BAD))
def test_the_transcript_check_fails_on_a_seeded_bad_copy(case):
    stack, mutate, expected = SEEDED_BAD[case]
    assert transcript_problems(good(stack)) == []
    problems = transcript_problems(mutate(good(stack)))
    assert any(expected in problem for problem in problems), problems


# --- the procedure file and its pointer ------------------------------------


def test_the_procedure_holds_no_fenced_block_with_an_install_command():
    installs = {
        row["Install"].strip("`") for rows in stack_sections().values() for row in rows
    }
    blocks = "\n".join(all_fenced_blocks(PROCEDURE_FILE.read_text(encoding="utf-8")))
    assert [cmd for cmd in sorted(installs) if cmd in blocks] == []


def test_the_skill_points_to_the_procedure_from_the_profile_section_only():
    pointer = "references/rest/tool-choice.md"
    assert pointer in h2_section(SKILL_TEXT, "Profile")
    assert pointer not in h2_section(SKILL_TEXT, "Steps")
    assert PROCEDURE_FILE.is_file()
