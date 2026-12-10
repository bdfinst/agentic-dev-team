"""The tool-choice procedure of the contract-testing skill: what a run prints for
the tool of each REST test type (`references/rest/tool-choice.md`).

Provenance. The transcripts under `fixtures/contract_testing/tool-choice/` are
not recordings of a live model run. Most were generated with the helpers in this
file (`expected_output`, `simulate`) and then traced against the procedure; the
four that cover the less common branches were written by hand from the
procedure text. They are snapshots of what the helpers print for a stack, its
roles and the answers of a user. They show that the helpers stay stable; they
cannot show that the helpers are right, because the helpers produced them. A
change to a transcript is a new transcript, never a fix to make a test pass.

Correctness is pinned by the literal assertions in the oracle section. Each is
written in the test itself, derived by hand from `tool-choice.md`, the checklist
and `tool-stacks.md`, and does not call `expected_output` or `simulate` to get
its expected value.

The transcripts under `fixtures/contract_testing/tool-choice/choice/` extend a
base transcript with the accept, change or skip question and the answers of a
user (the lines that start with `>`). `simulate` replays those answers against
the parsed sources, and `session_problems` compares what the replay prints with
what the transcript prints.

`expected_output` derives its result from the parsed `tool-stacks.md` section,
the REST profile's test types and the checklist sides, so a changed pin, tool
or mark fails the transcript until it is rewritten. Seeded-bad copies of one
transcript show that each rule can fail.

No test starts a tool or a container."""

from __future__ import annotations

import re
import sys
from functools import cache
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
MARKDOWN_LINK_TARGET = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")
TABLE_COLUMNS = ["Test type", "Tool", "Pin", "Mark"]


# --- what the sources say -------------------------------------------------


@cache
def stack_sections() -> dict[str, list[dict[str, str]]]:
    """The rows of each stack section of tool-stacks.md, by stack key."""
    return {
        name: table_rows(h2_section(STACKS_TEXT, name))
        for name in headings_outside_code(STACKS_TEXT, 2)
        if name != NOT_A_STACK_SECTION
    }


@cache
def detection_keys() -> list[str]:
    """The stack keys of the stack-detection table, plus the neutral stack."""
    rows = table_rows(h2_section(DETECTION_TEXT, "Stack detection"))
    return [row["Key"].strip("`") for row in rows] + [NEUTRAL_STACK]


@cache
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


# --- independent oracles: literals derived by hand --------------------------
#
# Each expected value below is written out from references/rest/tool-choice.md,
# the checklist sides in knowledge/contract-test-checklist.md and the sections
# of references/tool-stacks.md. None comes from `expected_output`, `simulate` or
# a transcript, so a helper that is wrong the same way as its transcripts still
# fails here.

SPECTRAL_NPM = "`npm install --save-exact @stoplight/spectral-cli@6.17.1`"
OASDIFF_GO = "`go install github.com/oasdiff/oasdiff@v1.42.0`"
PRISM_NPM = "`npm install --save-exact @stoplight/prism-cli@5.16.0`"
DREDD_NPM = "`npm install --save-exact dredd@14.1.0`"


def test_the_sides_that_each_test_type_cites_are_the_checklist_sides_without_both():
    # "Every operation has examples" is Side both, so Spec lint is provider only.
    assert type_sides() == {
        "Spec lint": {"provider"},
        "Breaking-change diff": {"provider", "consumer"},
        "Provider conformance": {"provider"},
        "Provider fuzzing": {"provider"},
        "Consumer request validation": {"consumer"},
        "Consumer tolerance": {"consumer"},
        "Live provider check": set(),
    }


def test_the_consumer_role_on_node_checks_only_oasdiff_and_prism():
    out = expected_output("node", {"consumer"}, set())
    assert out["tool stack"] == "node"
    assert out["checked"] == ["oasdiff", "prism"]
    assert out["table"] == [
        ["Breaking-change diff", "oasdiff", "1.42.0", "verified"],
        ["Consumer request validation", "prism", "5.16.0", "verified"],
        ["Consumer tolerance", "prism", "5.16.0", "verified"],
    ]
    assert out["install"] == [("oasdiff", OASDIFF_GO), ("prism", PRISM_NPM)]


def test_the_provider_role_on_cli_prints_four_rows_and_no_consumer_row():
    out = expected_output("cli", {"provider"}, set())
    assert out["table"] == [
        ["Spec lint", "spectral", "6.17.1", "verified"],
        ["Breaking-change diff", "oasdiff", "1.42.0", "verified"],
        ["Provider conformance", "schemathesis", "4.35.3", "verified"],
        ["Provider fuzzing", "schemathesis", "4.35.3", "verified"],
    ]
    assert out["checked"] == ["spectral", "oasdiff", "schemathesis"]
    assert [tool for tool, _ in out["install"]] == [
        "spectral",
        "oasdiff",
        "schemathesis",
    ]


def test_a_checklist_item_with_the_side_both_makes_no_test_type_apply():
    assert expected_output("cli", {"both"}, set())["table"] == []


def test_the_neutral_transcript_prints_the_four_provider_rows_by_hand():
    rows = [[r[c] for c in TABLE_COLUMNS] for r in table_rows(good("cli"))]
    assert rows == [
        ["Spec lint", "spectral", "6.17.1", "verified"],
        ["Breaking-change diff", "oasdiff", "1.42.0", "verified"],
        ["Provider conformance", "schemathesis", "4.35.3", "verified"],
        ["Provider fuzzing", "schemathesis", "4.35.3", "verified"],
    ]


def test_a_type_name_is_matched_as_written_in_the_table():
    types = [row[0] for row in expected_output("node", {"provider"}, set())["table"]]
    assert top_answer("change spec lint", types) is None
    assert top_answer("change Spec lint, Provider conformance", types) == (
        "change",
        ["Spec lint", "Provider conformance"],
    )
    assert top_answer("skip Provider fuzzing", types) == ("skip", ["Provider fuzzing"])
    assert top_answer("", types) == ("accept", [])


def test_a_menu_answer_is_a_row_number_or_one_word():
    assert menu_answer("2", 2) == ("row", 1)
    assert menu_answer("3", 2) is None
    assert menu_answer("0", 2) is None
    assert menu_answer("dredd", 2) == ("name", "dredd")
    assert menu_answer("a b", 2) is None
    assert menu_answer("", 2) is None


def test_two_changed_types_are_asked_in_the_order_given_and_dedupe_checks_and_installs():
    _, _, want = replay(session("change-two-types"))
    assert [t for t, _ in want["menus"]] == ["Spec lint", "Provider conformance"]
    assert want["checks"] == ["redocly", "dredd"]  # spectral, schemathesis ran before
    assert want["warnings"] == ["redocly", "schemathesis"]
    assert want["installs"] == [  # schemathesis printed its install in the base
        ("redocly", "`npm install --save-exact @redocly/cli@2.89.0`")
    ]
    assert want["table"][0] == ["Spec lint", "redocly", "2.89.0", "verified"]
    assert want["legend"] is False


def test_a_menu_answer_that_is_not_recognized_is_asked_once_more():
    _, _, want = replay(session("change-menu-answer-re-asked"))
    assert (want["prompts"], want["not recognized"]) == (2, 1)
    assert want["menu fallbacks"] == []
    assert want["warnings"] == ["schemathesis"]
    assert want["installs"] == []


def test_a_tool_named_for_a_type_with_no_row_for_it_has_no_pin_and_is_unverified():
    _, _, want = replay(session("change-name-for-a-type-without-a-row"))
    assert want["table"][3] == ["Provider fuzzing", "dredd", "-", "unverified"]
    assert want["checks"] == ["dredd"]
    assert want["installs"] == [("dredd", DREDD_NPM)]  # first row that names dredd
    assert want["legend"] is True


def test_a_type_name_in_the_wrong_case_is_not_recognized_and_asked_once_more():
    _, _, want = replay(session("unrecognized-type-case"))
    assert (want["questions"], want["not recognized"]) == (2, 1)
    assert want["fallback"] is False
    assert want["table"] is None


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


def test_the_skill_profile_section_links_to_the_procedure():
    targets = [
        (SKILL_DIR / target).resolve()
        for target in MARKDOWN_LINK_TARGET.findall(h2_section(SKILL_TEXT, "Profile"))
    ]
    assert PROCEDURE_FILE.resolve() in targets
    assert PROCEDURE_FILE.is_file()


# --- the accept, change or skip question ---------------------------------

CHOICE_TRANSCRIPTS = TRANSCRIPTS / "choice"
CHOICE_TEXT = h2_section(PROCEDURE_FILE.read_text(encoding="utf-8"), "Choice")
INSTALL_PREFIX = "- "


def fixed_line(name: str) -> str:
    """The text of the fixed line `name`, as the procedure's Fixed lines table
    holds it."""
    rows = {row["Name"]: row["Text"] for row in table_rows(CHOICE_TEXT)}
    return rows[name].strip("`")


def fixed_pattern(name: str) -> re.Pattern:
    """A pattern for the fixed line `name`, with each `<...>` open to any text."""
    parts = re.split(r"<[^>]+>", fixed_line(name))
    return re.compile("(.+)".join(re.escape(part) for part in parts))


def top_answer(answer: str, types: list[str]):
    """The kind and the test types of the answer to the question, or None when
    the answer is not recognized."""
    text = answer.strip()
    if text in ("", "accept"):
        return "accept", []
    match = re.fullmatch(r"(change|skip) (.+)", text)
    if match:
        named = match.group(2).split(", ")
        if all(n in types for n in named):
            return match.group(1), named
    return None


def menu_answer(answer: str, size: int):
    """The pick that the answer to a menu gives, or None when it is not
    recognized."""
    if re.fullmatch(r"\d+", answer):
        return ("row", int(answer) - 1) if 1 <= int(answer) <= size else None
    return ("name", answer) if re.fullmatch(r"\S+", answer) else None


def menu_rows(rows: list[dict], test_type: str, found: dict[str, bool]) -> list[dict]:
    """The rows of the menu of `test_type`: the detected tool, the suggested
    tool, then the alternatives, each tool once, with its note."""
    mine = [r for r in rows if r["Test type"] == test_type]
    suggested = next(r for r in mine if r["Role"] == SUGGESTED)
    in_order = [suggested] + [r for r in mine if r is not suggested]
    detected = next((r for r in in_order if found.get(r["Tool"])), None)
    ordered = ([detected] if detected else []) + [
        r for r in in_order if r is not detected
    ]
    notes = {
        id(r): ", ".join(
            [
                w
                for w, hit in (
                    ("detected", r is detected),
                    ("suggested", r is suggested),
                )
                if hit
            ]
        )
        for r in ordered
    }
    return [
        {
            "No.": str(n),
            "Tool": r["Tool"],
            "Pin": r["Pin"],
            "Mark": r["Mark"],
            "Note": notes[id(r)],
        }
        for n, r in enumerate(ordered, start=1)
    ]


def simulate(stack, roles, found, base_checked, base_installs, answers) -> dict:
    """What the choice prints for the answers, from the sources alone. `found`
    holds the result of each `command -v` of the transcript."""
    sections = stack_sections()
    rows = sections[stack if stack in sections else NEUTRAL_STACK]
    first_table = expected_output(stack, roles, {t for t, ok in found.items() if ok})[
        "table"
    ]
    types = [row[0] for row in first_table]
    pending = iter(answers)
    out = {
        "questions": 1, "not recognized": 0, "fallback": False, "prompts": 0,
        "menu fallbacks": [], "menus": [], "checks": [], "warnings": [],
        "installs": [], "table": None, "legend": False, "skipped": [], "used": 0,
    }  # fmt: skip
    checked = set(base_checked)
    printed_install = set(base_installs)

    def take() -> str:
        out["used"] += 1
        return next(pending, "<no answer>")

    def check(tool: str) -> None:
        if tool not in checked:
            checked.add(tool)
            out["checks"].append(tool)

    reply = top_answer(take(), types)
    if reply is None:
        out["questions"] += 1
        out["not recognized"] += 1
        reply = top_answer(take(), types)
        if reply is None:
            out["fallback"] = True
            reply = ("accept", [])
    kind, named = reply
    table = {row[0]: list(row) for row in first_table}
    for test_type in named if kind == "change" else []:
        for row in rows:
            if row["Test type"] == test_type:
                check(row["Tool"])
        menu = menu_rows(rows, test_type, found)
        out["menus"].append((test_type, menu))
        suggested = next(r for r in menu if "suggested" in r["Note"])
        out["prompts"] += 1
        pick = menu_answer(take(), len(menu))
        if pick is None:
            out["not recognized"] += 1
            out["prompts"] += 1
            pick = menu_answer(take(), len(menu))
        if pick is None:
            out["menu fallbacks"].append(suggested["Tool"])
            pick = ("row", int(suggested["No."]) - 1)
        tool = menu[pick[1]]["Tool"] if pick[0] == "row" else pick[1]
        row = next(
            (r for r in rows if r["Test type"] == test_type and r["Tool"] == tool), None
        )
        table[test_type] = [
            test_type,
            tool,
            row["Pin"] if row else "-",
            row["Mark"] if row else "unverified",
        ]
        check(tool)
        if not found.get(tool) and tool not in printed_install:
            out["warnings"].append(tool)
            listed = next((r for r in rows if r["Tool"] == tool), None)
            out["installs"].append(
                (
                    tool,
                    listed["Install"] if listed else fixed_line("no install command"),
                )
            )
            printed_install.add(tool)
        elif not found.get(tool):
            out["warnings"].append(tool)
    for test_type in named if kind == "skip" else []:
        del table[test_type]
        out["skipped"].append(test_type)
    if kind != "accept":
        out["table"] = list(table.values())
        out["legend"] = any(r[3] == "unverified" for r in out["table"])
    return out


def parse_choice(lines: list[str]) -> dict:
    """What a transcript prints from the question on."""
    out = {
        "questions": 0, "not recognized": 0, "fallback": False, "prompts": 0,
        "menu fallbacks": [], "menus": [], "checks": [], "warnings": [],
        "installs": [], "table": None, "legend": False, "skipped": [],
        "answers": [], "other runs": [],
    }  # fmt: skip
    warning, menu_fallback = fixed_pattern("warning"), fixed_pattern("menu fallback")
    skipped = fixed_pattern("skipped")
    heading = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append(lines[i])
                i += 1
            rows = table_rows("\n".join(block))
            if "No." in rows[0]:
                out["menus"].append((heading.removesuffix(":"), rows))
            else:
                out["table"] = [[r[c] for c in TABLE_COLUMNS] for r in rows]
            continue
        i += 1
        if line == fixed_line("question"):
            out["questions"] += 1
        elif line == ">" or line.startswith("> "):
            out["answers"].append(line[2:])
        elif line == fixed_line("not recognized"):
            out["not recognized"] += 1
        elif line == fixed_line("fallback"):
            out["fallback"] = True
        elif line == fixed_line("menu prompt"):
            out["prompts"] += 1
        elif m := menu_fallback.fullmatch(line):
            out["menu fallbacks"].append(m.group(1))
        elif m := CHECK.match(line):
            out["checks"].append(m.group(1))
        elif line.startswith("$ "):
            out["other runs"].append(line)
        elif m := warning.fullmatch(line):
            out["warnings"].append(m.group(1))
        elif m := INSTALL_LINE.match(line):
            out["installs"].append(m.groups())
        elif line == fixed_line("legend"):
            out["legend"] = True
        elif m := skipped.fullmatch(line):
            out["skipped"].append(m.group(1))
        if line.strip():
            heading = line
    return out


def split_session(text: str) -> tuple[str, list[str]]:
    lines = text.splitlines()
    start = lines.index(fixed_line("question"))
    return "\n".join(lines[:start]) + "\n", lines[start:]


def replay(text: str) -> tuple[str, dict, dict]:
    """The base part of a choice transcript, what its choice part prints, and
    what `simulate` prints for the answers that the part holds."""
    base, choice = split_session(text)
    found = {
        m.group(1): m.group(2) != NOT_FOUND
        for m in map(CHECK.match, text.splitlines())
        if m
    }
    base_checked = {m.group(1) for m in map(CHECK.match, base.splitlines()) if m}
    base_installs = {
        m.group(1) for m in map(INSTALL_LINE.match, base.splitlines()) if m
    }
    actual = parse_choice(choice)
    want = simulate(
        header(text, "stack"),
        set(header(text, "given roles").split(", ")),
        found,
        base_checked,
        base_installs,
        actual["answers"],
    )
    return base, actual, want


def session_problems(text: str) -> list[str]:
    """Why `text` is not what a run prints for the answers it holds. Empty when
    the base part passes `transcript_problems` and the choice part has the
    questions, menus, warnings, install lines, final table, legend and skipped
    lines that `simulate` gives."""
    base, actual, want = replay(text)
    problems = transcript_problems(base)
    if actual["other runs"]:
        problems.append(f"ran {actual['other runs']}, not a presence check")
    if want["used"] != len(actual["answers"]):
        problems.append(f"answers used {want['used']} of {len(actual['answers'])}")
    for key in ("questions", "not recognized", "fallback", "prompts", "menu fallbacks",
                "warnings", "installs", "skipped", "legend"):  # fmt: skip
        if actual[key] != want[key]:
            problems.append(f"{key}: printed {actual[key]!r}, expected {want[key]!r}")
    if sorted(actual["checks"]) != sorted(want["checks"]):
        problems.append(
            f"checks: printed {actual['checks']}, expected {want['checks']}"
        )
    if [t for t, _ in actual["menus"]] != [t for t, _ in want["menus"]]:
        problems.append("menus: printed for other test types than expected")
    for (test_type, printed), (_, expected) in zip(
        actual["menus"], want["menus"], strict=False
    ):
        if printed != expected:
            problems.append(
                f"menu of {test_type}: printed {printed}, expected {expected}"
            )
    if actual["table"] != want["table"]:
        problems.append(
            f"final table: printed {actual['table']}, expected {want['table']}"
        )
    return problems


def session(name: str) -> str:
    return (CHOICE_TRANSCRIPTS / f"{name}.txt").read_text(encoding="utf-8")


SESSIONS = sorted(path.stem for path in CHOICE_TRANSCRIPTS.glob("*.txt"))


def test_the_choice_transcripts_exist():
    assert SESSIONS


@pytest.mark.parametrize("name", SESSIONS)
def test_each_choice_transcript_follows_the_choice_rules(name):
    assert session_problems(session(name)) == []


def covered_cases() -> set[str]:
    """The cases that the transcripts replay, read from the replay."""
    cases: set[str] = set()
    for name in SESSIONS:
        _, _, want = replay(session(name))
        cases.add(
            "one question" if want["questions"] == 1 and want["table"] is None else ""
        )
        cases.add("question re-asked" if want["questions"] == 2 else "")
        cases.add("fallback to suggested tools" if want["fallback"] else "")
        cases.add("fallback to suggested tool" if want["menu fallbacks"] else "")
        cases.add("skip" if want["skipped"] else "")
        cases.add("legend" if want["legend"] else "")
        cases.add("install of a chosen tool" if want["installs"] else "")
        cases.add(
            "warning without install"
            if len(want["warnings"]) > len(want["installs"])
            else ""
        )
        for _, menu in want["menus"]:
            notes = [r["Note"] for r in menu]
            cases.add(
                "menu: detected is suggested" if notes[0] == "detected, suggested"
                else "menu: detected is not suggested" if notes[0] == "detected"
                else "menu: nothing detected"
            )  # fmt: skip
        cases.add("several types changed" if len(want["menus"]) > 1 else "")
        cases.add(
            "menu answer re-asked"
            if want["prompts"] > len(want["menus"]) and not want["menu fallbacks"]
            else ""
        )
        cases.add(
            "a tool outside the table"
            if any(r[2] == "-" for r in (want["table"] or []))
            else ""
        )
    return cases - {""}


def test_the_choice_transcripts_cover_each_case_of_the_choice():
    assert covered_cases() == {
        "one question", "question re-asked", "fallback to suggested tools",
        "fallback to suggested tool", "skip", "legend", "install of a chosen tool",
        "warning without install", "menu: detected is suggested",
        "menu: detected is not suggested", "menu: nothing detected",
        "a tool outside the table", "several types changed", "menu answer re-asked",
    }  # fmt: skip


# --- seeded-bad copies of the choice transcripts --------------------------


def line_of(text: str, start: str, nth: int = 0) -> int:
    return lines_where(text, lambda ln: ln.startswith(start))[nth]


def drop_starting(text: str, start: str, nth: int = 0) -> str:
    return drop_line(text, line_of(text, start, nth))


def repeat_line(text: str, start: str, nth: int = 0) -> str:
    index = line_of(text, start, nth)
    return add_line(text, index, text.splitlines()[index])


def swap_lines(text: str, first: int, second: int) -> str:
    lines = text.splitlines()
    lines[first], lines[second] = lines[second], lines[first]
    return "\n".join(lines) + "\n"


def menu_line(text: str, row: int) -> int:
    """Index of data row `row` of the first printed menu."""
    return line_of(text, "| 1 |") + row


QUESTION_LINE = fixed_line("question")

SEEDED_BAD_CHOICE = {
    "a second question after an answer that was accepted": (
        "accept",
        lambda t: t + QUESTION_LINE + "\n",
        "questions: printed 2",
    ),
    "a re-ask that never repeats the question": (
        "unrecognized-then-enter",
        lambda t: drop_line(t, line_of(t, QUESTION_LINE, 1)),
        "questions: printed 1",
    ),
    "a third question after two unrecognized answers": (
        "unrecognized-twice",
        lambda t: t + QUESTION_LINE + "\n",
        "questions: printed 3",
    ),
    "a second unrecognized answer that does not say the suggested tools are used": (
        "unrecognized-twice",
        lambda t: drop_starting(t, fixed_line("fallback")),
        "fallback: printed False",
    ),
    "a menu that lists the suggested tool before the detected tool": (
        "change-detected-is-not-suggested",
        lambda t: swap_lines(t, menu_line(t, 0), menu_line(t, 1)),
        "menu of Spec lint",
    ),
    "a menu that lists the tool twice when detected is suggested": (
        "change-detected-is-suggested",
        lambda t: repeat_line(t, "| 1 |"),
        "menu of Spec lint",
    ),
    "a menu that leaves out an alternative": (
        "change-nothing-detected",
        lambda t: drop_line(t, menu_line(t, 1)),
        "menu of Provider conformance",
    ),
    "a menu that lists an alternative before the suggested tool": (
        "change-nothing-detected",
        lambda t: swap_lines(t, menu_line(t, 0), menu_line(t, 1)),
        "menu of Provider conformance",
    ),
    "a menu fallback to a tool other than the suggested tool": (
        "change-menu-fallback",
        lambda t: t.replace("suggested tool: spectral", "suggested tool: redocly"),
        "menu fallbacks",
    ),
    "a tool outside the table marked verified": (
        "change-tool-outside-table",
        lambda t: t.replace(
            "| mockoon | - | unverified |", "| mockoon | - | verified |"
        ),
        "final table",
    ),
    "a tool outside the table with a pin": (
        "change-tool-outside-table",
        lambda t: t.replace("| mockoon | - |", "| mockoon | 1.0.0 |"),
        "final table",
    ),
    "an unverified tool with no legend": (
        "change-nothing-detected",
        lambda t: drop_starting(t, fixed_line("legend")),
        "legend: printed False",
    ),
    "a tool that is not installed with no warning": (
        "change-detected-is-suggested",
        lambda t: drop_starting(t, "warning:"),
        "warnings: printed []",
    ),
    "a tool that is not installed with no install command": (
        "change-detected-is-suggested",
        lambda t: drop_starting(t, "- redocly:"),
        "installs: printed []",
    ),
    "an install command printed twice": (
        "change-detected-is-suggested",
        lambda t: repeat_line(t, "- redocly:"),
        "installs: printed",
    ),
    "an install command printed again for a tool that has one": (
        "change-menu-fallback",
        lambda t: add_line(
            t, line_of(t, "| Test type", 1), "- spectral: `npm install spectral`"
        ),
        "installs: printed",
    ),
    "a menu tool that the run never checked": (
        "change-detected-is-suggested",
        lambda t: drop_starting(t, "$ command -v redocly"),
        "checks: printed",
    ),
    "an install command that the run executed": (
        "change-detected-is-suggested",
        lambda t: add_line(
            t,
            line_of(t, "$ command -v redocly"),
            "$ npm install @redocly/cli -> added 1 package",
        ),
        "not a presence check",
    ),
    "a type name in the wrong case taken as a valid answer": (
        "unrecognized-type-case",
        lambda t: drop_starting(drop_starting(t, "Not recognized."), QUESTION_LINE, 1),
        "not recognized: printed 0",
    ),
    "a second type of a change answer that is never asked": (
        "change-two-types",
        lambda t: drop_starting(t, "Provider conformance:"),
        "menus: printed for other test types",
    ),
    "a menu answer that is re-asked with no prompt": (
        "change-menu-answer-re-asked",
        lambda t: drop_line(t, line_of(t, fixed_line("menu prompt"), 1)),
        "prompts: printed 1",
    ),
    "a tool that tool-stacks lists for another type given that type's pin": (
        "change-name-for-a-type-without-a-row",
        lambda t: t.replace(
            "| dredd | - | unverified |", "| dredd | 14.1.0 | unverified |"
        ),
        "final table",
    ),
    "a skipped type that stays in the table": (
        "skip",
        lambda t: add_line(
            t,
            line_of(t, "| Provider conformance", 1),
            "| Provider fuzzing | schemathesis | 4.35.3 | verified |",
        ),
        "final table",
    ),
    "a skipped type with no not-applicable line": (
        "skip",
        lambda t: drop_starting(t, "not applicable:"),
        "skipped: printed []",
    ),
    "a skipped type with another reason": (
        "skip",
        lambda t: t.replace("skipped by user", "not needed"),
        "skipped: printed []",
    ),
}


@pytest.mark.parametrize("case", sorted(SEEDED_BAD_CHOICE))
def test_the_choice_check_fails_on_a_seeded_bad_copy(case):
    name, mutate, expected = SEEDED_BAD_CHOICE[case]
    assert session_problems(session(name)) == []
    problems = session_problems(mutate(session(name)))
    assert any(expected in problem for problem in problems), problems
