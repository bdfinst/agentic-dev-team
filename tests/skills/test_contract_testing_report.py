"""contract-testing/references/report-and-rerun.md and the shipped
`contract_report` script: the status table, the layout order, the result
rollup, the coverage reasons, the generated-file header, the write boundary,
and the rerun rules. The script tests run real git repos in a temp directory.
No test starts a container."""

from __future__ import annotations

import hashlib
import itertools
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from contract_testing_spec_patch_evaluator import APPLY, patch_name, run_flow
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    fenced_blocks,
    flag_listed_in_help,
    h2_section,
    section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from contract_report import (
    HEADER_MARKER,
    INTERRUPTED_CLEAN,
    RESULT_PREFIX,
    TEST_STATUSES,
    TREE_CHANGED,
    main,
    rollup,
    split_header,
    stamp,
    state,
)
from tool_preferences import PREFERENCES_PATH

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
REPORT_FILE = SKILL_DIR / "references" / "report-and-rerun.md"
SCRIPT_FILE = SKILL_DIR / "scripts" / "contract_report.py"

STATUS_ORDER = ["verified", "vacuous", "contract-violation", "setup-error", "not-run"]
LAYOUT_ORDER = [
    "Verdict",
    "Status table",
    "Coverage",
    "Checklist coverage",
    "Orphans and drafts",
    "Edited, not updated",
    "Pipeline commands",
    "Result line",
]
UNCOVERED_REASONS = [
    "no examples",
    "unsupported artifact type",
    "runner not available for the stack",
    "tool missing",
    "role not selected",
    "skipped by user",
]
# The status each numbered rule of the Statuses section gives, in rule order.
RULE_STATUSES = [
    "not-run",
    "setup-error",
    "contract-violation",
    "vacuous",
    "setup-error",
    "verified",
]
PRECEDENCE = ["failed", "not-run", "passed"]
NO_TESTS = "no tests"
HEADER_BLOCK_TAG = "contract-testing-header"
# The result-rollup cases: each test-status set and the result it must give.
OUTLINE_ROWS = [
    (["verified", "verified"], "passed"),
    (["verified", "vacuous"], "failed"),
    (["verified", "contract-violation"], "failed"),
    (["verified", "setup-error"], "failed"),
    (["verified", "not-run"], "not-run"),
    (["setup-error", "not-run"], "failed"),
]
SETUP_CAUSES = [
    "Image pull fails",
    "Port in use",
    "Container start timeout",
    "Async run fails with no reason line",
]
PLACEHOLDER = re.compile(
    r"<(?:target|component|image|port|container|broker container)>"
)
RESULT_CELL = re.compile(r"`contract-testing-result: ([^`]+)`")
CODE_SPAN = re.compile(r"`([^`]+)`")
SCRIPT_COMMAND = re.compile(r"contract_report\.py ((?:tree |scratch )?\w+)")
SELF_LINK = re.compile(r"\]\(#([\w-]+)\)")
REPORT_LINK = re.compile(r"\]\((?:[\w./-]*)report-and-rerun\.md#([\w-]+)\)")


@pytest.fixture(scope="module")
def report_text() -> str:
    return REPORT_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def skill_text() -> str:
    return SKILL_FILE.read_text(encoding="utf-8")


def tokens(cell: str) -> set[str]:
    """The comma-separated items of a table cell, without code backticks."""
    return {item.strip().strip("`") for item in cell.split(",")}


def result_table(report_text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(report_text, "Result"))


def result_table_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the rollup table cannot be evaluated by first match. Empty when the
    orders run 1, 2, 3 and the status tokens of the rows split the five test
    statuses, `tree-changed`, and no tests with no token twice."""
    orders = [row["Order"] for row in rows]
    if orders != [str(n) for n in range(1, len(rows) + 1)]:
        return [f"orders {orders} are not 1..{len(rows)}"]
    listed = [t for row in rows for t in sorted(tokens(row["Inputs that give it"]))]
    expected = TEST_STATUSES | {TREE_CHANGED, NO_TESTS}
    problems = []
    if set(listed) != expected:
        problems.append(
            f"missing {sorted(expected - set(listed))}, extra {sorted(set(listed) - expected)}"
        )
    if len(listed) != len(set(listed)):
        problems.append(f"token listed twice in {sorted(listed)}")
    return problems


def evaluate(rows: list[dict[str, str]], statuses: list[str]) -> str:
    """The result of `statuses` by the rollup table: the first row, in table
    order, whose status tokens hold any of the statuses. No statuses is the
    `no tests` token."""
    seen = set(statuses) or {NO_TESTS}
    for row in rows:
        if tokens(row["Inputs that give it"]) & seen:
            return row["Result"].strip("`")
    raise ValueError(f"no row matches {statuses}")


def rule_statuses(report_text: str) -> list[str]:
    """The status that each numbered rule of the Statuses section ends with: the
    code span after the rule's last colon."""
    rules = re.findall(
        r"^\d+\. (.+)$", h2_section(report_text, "Statuses"), re.MULTILINE
    )
    return [CODE_SPAN.findall(rule.rsplit(":", 1)[1])[0] for rule in rules]


def status_table_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the status table is not the five statuses in order, each with a
    meaning and a next action."""
    names = [row["Status"].strip("`") for row in rows]
    if names != STATUS_ORDER:
        return [f"statuses {names} differ from {STATUS_ORDER}"]
    return [
        f"{name}: empty {column}"
        for name, row in zip(names, rows, strict=True)
        for column in ("Meaning", "Next action")
        if not row[column]
    ]


def stop_results(skill_text: str) -> set[str]:
    cells = [
        row["Result line"]
        for row in table_rows(h2_section(skill_text, "Stop conditions"))
    ]
    return {m.group(1) for cell in cells if (m := RESULT_CELL.search(cell))}


def heading_anchor(heading: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def anchors(text: str) -> set[str]:
    return {
        heading_anchor(m.group(1))
        for m in re.finditer(r"^#{2,4} (.+)$", text, re.MULTILINE)
    }


def uncovered_problems(rows: list[dict[str, str]]) -> list[str]:
    reasons = [row["Reason"] for row in rows]
    if reasons != UNCOVERED_REASONS:
        return [f"reasons {reasons} differ from {UNCOVERED_REASONS}"]
    return [f"{row['Reason']}: empty Use when" for row in rows if not row["Use when"]]


def cause_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the setup-error causes lack a cause line or a next command, or name
    an unquoted placeholder in the command."""
    causes = [row["Cause"] for row in rows]
    if causes != SETUP_CAUSES:
        return [f"causes {causes} differ from {SETUP_CAUSES}"]
    problems = []
    for row in rows:
        for column in ("Cause line names", "Next command"):
            if not row[column]:
                problems.append(f"{row['Cause']}: empty {column}")
        command = row["Next command"]
        unquoted = [
            m.group(0)
            for m in PLACEHOLDER.finditer(command)
            if command[: m.start()].count('"') % 2 == 0
        ]
        problems += [f"{row['Cause']}: {name} is not quoted" for name in unquoted]
    return problems


# --- the status table -------------------------------------------------------


def test_status_table_lists_the_five_statuses_with_a_meaning_and_next_action(
    report_text,
):
    rows = table_rows(h2_section(report_text, "Statuses"))
    assert status_table_problems(rows) == []


def test_status_table_matches_the_statuses_the_script_accepts(report_text):
    rows = table_rows(h2_section(report_text, "Statuses"))
    assert {row["Status"].strip("`") for row in rows} == TEST_STATUSES


def test_skill_glossary_defines_the_same_statuses_as_the_status_table(
    skill_text, report_text
):
    glossary = {row["Term"] for row in table_rows(h2_section(skill_text, "Glossary"))}
    table = {
        row["Status"].strip("`")
        for row in table_rows(h2_section(report_text, "Statuses"))
    }
    assert table <= glossary


GOOD_STATUS_ROWS = [
    {"Status": f"`{name}`", "Meaning": "m", "Next action": "n"} for name in STATUS_ORDER
]


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (GOOD_STATUS_ROWS, []),
        (
            GOOD_STATUS_ROWS[:4],
            [f"statuses {STATUS_ORDER[:4]} differ from {STATUS_ORDER}"],
        ),
        (
            [
                *GOOD_STATUS_ROWS,
                {"Status": "`extra`", "Meaning": "m", "Next action": "n"},
            ],
            [f"statuses {[*STATUS_ORDER, 'extra']} differ from {STATUS_ORDER}"],
        ),
        (
            [
                GOOD_STATUS_ROWS[0],
                {**GOOD_STATUS_ROWS[1], "Next action": ""},
                *GOOD_STATUS_ROWS[2:],
            ],
            ["vacuous: empty Next action"],
        ),
        (
            [{**GOOD_STATUS_ROWS[0], "Meaning": ""}, *GOOD_STATUS_ROWS[1:]],
            ["verified: empty Meaning"],
        ),
    ],
)
def test_status_check_flags_a_missing_extra_or_incomplete_status(rows, expected):
    assert status_table_problems(rows) == expected


# contract-pin: schema-field: status of each numbered rule, in order
def test_status_rules_resolve_the_unmutated_run_before_the_mutations(report_text):
    assert rule_statuses(report_text) == RULE_STATUSES


# --- the layout -------------------------------------------------------------


# contract-pin: anchor: report section order
def test_layout_lists_the_sections_in_order_with_the_result_line_last(report_text):
    rows = table_rows(h2_section(report_text, "Layout"))
    assert [row["Section"] for row in rows] == LAYOUT_ORDER
    assert [row["Order"] for row in rows] == [str(n) for n in range(1, 9)]


# --- the rollup -------------------------------------------------------------


def test_rollup_table_splits_every_status_between_its_rows(report_text):
    assert result_table_problems(result_table(report_text)) == []


# contract-pin: anchor: rollup precedence
def test_rollup_precedence_is_failed_then_not_run_then_passed(report_text):
    rows = result_table(report_text)
    assert [row["Result"].strip("`") for row in rows] == PRECEDENCE


@pytest.mark.parametrize(("statuses", "expected"), OUTLINE_ROWS)
def test_rollup_table_gives_each_status_set_its_result(report_text, statuses, expected):
    assert evaluate(result_table(report_text), statuses) == expected


def test_rollup_table_gives_no_tests_the_not_run_result(report_text):
    assert evaluate(result_table(report_text), []) == "not-run"


def test_rollup_table_gives_a_changed_tree_the_failed_result(report_text):
    assert evaluate(result_table(report_text), ["verified", TREE_CHANGED]) == "failed"


def reversed_rows(report_text: str) -> list[dict[str, str]]:
    return list(reversed(result_table(report_text)))


def test_a_table_with_passed_first_gives_a_vacuous_run_the_passed_result(report_text):
    flipped = reversed_rows(report_text)
    assert evaluate(flipped, ["verified", "vacuous"]) == "passed"


def test_a_reversed_table_fails_the_order_check(report_text):
    flipped = reversed_rows(report_text)
    assert result_table_problems(flipped) == [
        f"orders {[r['Order'] for r in flipped]} are not 1..3"
    ]


def test_table_check_flags_a_status_missing_from_every_row(report_text):
    rows = result_table(report_text)
    rows[0] = {
        **rows[0],
        "Inputs that give it": "`vacuous`, `setup-error`, `tree-changed`",
    }
    assert result_table_problems(rows) == ["missing ['contract-violation'], extra []"]


def test_table_check_flags_a_status_listed_in_two_rows(report_text):
    rows = result_table(report_text)
    rows[2] = {**rows[2], "Inputs that give it": "`verified`, `not-run`"}
    assert result_table_problems(rows) == [
        "token listed twice in "
        + str(sorted(t for r in rows for t in tokens(r["Inputs that give it"])))
    ]


ALL_TOKENS = sorted(TEST_STATUSES | {TREE_CHANGED})
COMBINATIONS = [
    list(combo)
    for size in range(4)
    for combo in itertools.combinations_with_replacement(ALL_TOKENS, size)
]


def test_script_rollup_agrees_with_the_doc_table_for_every_status_combination(
    report_text,
):
    rows = result_table(report_text)
    disagreements = [
        (combo, rollup(combo), evaluate(rows, combo))
        for combo in COMBINATIONS
        if rollup(combo) != evaluate(rows, combo)
    ]
    assert disagreements == []


def test_result_values_are_the_stop_table_results_plus_passed_and_failed(
    skill_text, report_text
):
    allowed = stop_results(skill_text) | {"passed", "failed"}
    produced = {rollup(combo) for combo in COMBINATIONS}
    assert produced <= allowed
    assert {row["Result"].strip("`") for row in result_table(report_text)} <= allowed


# contract-pin: schema-field: result line prefix shared with the script
def test_final_line_prefix_is_the_one_the_skill_prints(skill_text):
    assert f"{RESULT_PREFIX}<" in h2_section(skill_text, "Final line")


def test_unknown_status_is_rejected():
    with pytest.raises(ValueError, match="unknown status"):
        rollup(["verified", "passing"])


# --- coverage and setup errors ---------------------------------------------


# contract-pin: anchor: the six uncovered reasons
def test_uncovered_reasons_are_exactly_the_six_the_report_allows(report_text):
    assert uncovered_problems(table_rows(h2_section(report_text, "Coverage"))) == []


@pytest.mark.parametrize(
    ("reasons", "expected"),
    [
        (UNCOVERED_REASONS, []),
        (
            UNCOVERED_REASONS[:3],
            [f"reasons {UNCOVERED_REASONS[:3]} differ from {UNCOVERED_REASONS}"],
        ),
        (
            [*UNCOVERED_REASONS, "vague"],
            [
                f"reasons {[*UNCOVERED_REASONS, 'vague']} differ from {UNCOVERED_REASONS}"
            ],
        ),
    ],
)
def test_reason_check_flags_a_missing_or_extra_reason(reasons, expected):
    rows = [{"Reason": reason, "Use when": "u"} for reason in reasons]
    assert uncovered_problems(rows) == expected


# contract-pin: anchor: setup-error causes, each with a cause line and a quoted command
def test_each_setup_failure_has_a_cause_line_and_a_quoted_next_command(report_text):
    setup_errors = section(
        report_text,
        r"^### Setup errors",
        boundary_pattern=r"^## ",
        include_start_line=False,
    )
    assert cause_problems(table_rows(setup_errors)) == []


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ('`docker pull "<image>"`', []),
        ("`docker pull <image>`", ["Image pull fails: <image> is not quoted"]),
        ("", ["Image pull fails: empty Next command"]),
    ],
)
def test_cause_check_flags_an_empty_or_unquoted_command(command, expected):
    rows = [
        {"Cause": cause, "Cause line names": "c", "Next command": "x"}
        for cause in SETUP_CAUSES
    ]
    rows[0] = {**rows[0], "Next command": command}
    assert cause_problems(rows) == expected


# --- header, links, and the commands the doc names -------------------------


def header_template(report_text: str) -> str:
    return fenced_blocks(report_text, HEADER_BLOCK_TAG)[0]


def instantiate(template: str, comment: str, digest: str) -> str:
    return template.replace("<comment>", comment).replace("<64 hex digits>", digest)


# contract-pin: schema-field: header format hash field
def test_header_format_holds_the_marker_and_a_sha256_field(report_text):
    template = header_template(report_text)
    assert template.startswith("<comment> ")
    assert template.count(HEADER_MARKER) == 1
    assert template.endswith(f"{HEADER_MARKER}<64 hex digits>")


def test_a_header_built_from_the_doc_format_is_read_by_the_script(report_text):
    digest = "ab" * 32
    line = instantiate(header_template(report_text), "#", digest)
    assert split_header(f"{line}\nbody\n") == (digest, "body\n")


def script_help(*words: str) -> str:
    """The `--help` output of the script after `words`, without colour."""
    env = {**os.environ, "NO_COLOR": "1"}
    env.pop("FORCE_COLOR", None)
    done = subprocess.run(
        [sys.executable, str(SCRIPT_FILE), *words, "--help"],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return done.stdout


def test_every_script_command_the_doc_names_exists(report_text):
    named = set(SCRIPT_COMMAND.findall(report_text))
    assert named >= {"result", "stamp", "state", "tree record", "tree verify"}
    for command in sorted(named):
        assert script_help(*command.split())


def test_every_flag_the_doc_names_is_listed_by_its_command(report_text):
    expected = {
        "--comment": "stamp",
        "--allow": "tree verify",
        "--generated-root": "tree verify",
        "--interrupted": "tree verify",
    }
    for flag, command in expected.items():
        assert flag in report_text
        assert flag_listed_in_help(flag, script_help(*command.split()))


def test_every_link_into_report_and_rerun_resolves_to_a_heading(report_text):
    known = anchors(report_text)
    broken = {}
    for path in sorted(SKILL_DIR.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        names = REPORT_LINK.findall(text)
        if path == REPORT_FILE:
            names += SELF_LINK.findall(text)
        broken_here = sorted({name for name in names if name not in known})
        if broken_here:
            broken[path.name] = broken_here
    assert broken == {}


# contract-pin: anchor: the sections that the skill links into the report file
def test_skill_links_the_boundary_statuses_layout_result_and_reruns(skill_text):
    linked = set(REPORT_LINK.findall(skill_text))
    assert {"write-boundary", "statuses", "layout", "result", "reruns"} <= linked


# --- header, state, and rerun behavior -------------------------------------

BODY = "operation: GET /orders/{id}\nbody line\n"


def stamped(body: str = BODY, comment: str = "# {}") -> str:
    return stamp(body, comment)


def test_a_stamped_file_is_own():
    assert state(stamped()) == "own"


def test_an_edited_body_makes_the_file_edited():
    assert state(stamped().replace("body line", "changed line")) == "edited"


def test_a_file_without_a_header_is_foreign():
    assert state(BODY) == "foreign"


def test_stamping_an_unchanged_body_again_changes_no_byte():
    once = stamped()
    assert stamp(once, "# {}") == once


def test_stamping_an_edited_file_replaces_the_header_hash():
    edited = stamped().replace("body line", "changed line")
    again = stamp(edited, "# {}")
    assert state(again) == "own"
    assert again.count(HEADER_MARKER) == 1


def test_a_header_after_a_shebang_line_is_read():
    text = "#!/usr/bin/env python3\n" + stamped()
    assert split_header(text)[0] is not None
    assert state(text) == "own"


def test_crlf_line_endings_give_the_same_hash():
    assert state(stamped().replace("\n", "\r\n")) == "own"


def test_the_header_names_the_sha256_of_the_body_below_it():
    digest, body = split_header(stamped())
    assert body == BODY
    assert digest == hashlib.sha256(BODY.encode()).hexdigest()


def test_a_header_in_an_html_comment_is_read():
    assert state(stamped(comment="<!-- {} -->")) == "own"


def test_stamping_puts_the_header_after_a_shebang_line():
    lines = stamp("#!/bin/sh\necho hi\n", "# {}").split("\n")
    assert lines[0] == "#!/bin/sh"
    assert HEADER_MARKER in lines[1]
    assert lines[2:] == ["echo hi", ""]


def test_stamping_puts_the_header_after_an_xml_declaration():
    text = stamp('<?xml version="1.0"?>\n<a/>\n', "<!-- {} -->")
    assert text.split("\n")[0] == '<?xml version="1.0"?>'
    assert state(text) == "own"


def test_stamping_an_edited_shebang_file_keeps_the_shebang_line():
    edited = stamp("#!/bin/sh\necho hi\n", "# {}").replace("echo hi", "echo bye")
    again = stamp(edited, "# {}")
    assert again.split("\n")[0] == "#!/bin/sh"
    assert again.count(HEADER_MARKER) == 1
    assert state(again) == "own"


def test_stamping_keeps_a_byte_order_mark_first():
    text = stamp("﻿body\n", "// {}")
    assert text.startswith("﻿// " + HEADER_MARKER)
    assert state(text) == "own"


def test_stamping_a_crlf_file_again_changes_no_byte():
    once = stamp("one\r\ntwo\r\n", "# {}")
    assert "\r\n" in once
    assert stamp(once, "# {}") == once


def test_a_stamped_file_with_a_lone_carriage_return_reads_back_as_own(tmp_path, capsys):
    path = tmp_path / "Lone.java"
    path.write_bytes(b"class A {}\rclass B {}\n")
    assert main(["stamp", "--comment", "// {}", str(path)]) == 0
    assert main(["state", str(path)]) == 0
    assert capsys.readouterr().out == "own\n"


def test_stamping_keeps_the_file_mode(tmp_path):
    path = tmp_path / "run.sh"
    path.write_text("echo hi\n", encoding="utf-8")
    path.chmod(0o750)
    assert main(["stamp", "--comment", "# {}", str(path)]) == 0
    assert path.stat().st_mode & 0o777 == 0o750


def test_a_comment_template_with_other_braces_is_filled_literally():
    text = stamp("body\n", "{{!-- {} --}}")
    assert text.startswith("{{!-- " + HEADER_MARKER)
    assert state(text) == "own"


# --- the tree check against real git repos ---------------------------------


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    (root / ".gitignore").write_text("target/\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "Service.java").write_text("class Service {}\n", encoding="utf-8")
    (root / "pipeline.yml").write_text("steps: []\n", encoding="utf-8")
    (root / "logo.bin").write_bytes(b"\xff\xfe\x00\x01")
    (root / "target").mkdir()
    (root / "target" / "out.class").write_text("bytes", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def record_at(repo: Path, path: Path | None = None) -> Path:
    path = path or repo / "target" / "contract-testing-scratch" / "tree-hashes.json"
    assert main(["tree", "record", str(repo), str(path)]) == 0
    return path


@pytest.fixture
def record(repo):
    return record_at(repo)


def verify(repo: Path, record: Path, capsys, *flags: str) -> tuple[int, str]:
    capsys.readouterr()
    code = main(["tree", "verify", str(repo), str(record), *flags])
    return code, capsys.readouterr().out


def allow(*names: str) -> list[str]:
    return [part for name in names for part in ("--allow", name)]


def test_an_untouched_tree_verifies(repo, record, capsys):
    assert verify(repo, record, capsys) == (0, "")


def test_a_tree_with_a_binary_file_verifies_and_reports_a_change_to_it(
    repo, record, capsys
):
    assert verify(repo, record, capsys) == (0, "")
    (repo / "logo.bin").write_bytes(b"\x00\x01\x02")
    code, out = verify(repo, record, capsys)
    assert code == 1
    assert "logo.bin: changed during the run" in out


def test_build_output_in_an_ignored_directory_never_trips_the_check(
    repo, record, capsys
):
    (repo / "target" / "out.class").write_text("rebuilt", encoding="utf-8")
    (repo / "target" / "new.class").write_text("new", encoding="utf-8")
    assert verify(repo, record, capsys) == (0, "")


def test_a_changed_hand_written_file_is_a_hard_error_with_the_restore_command(
    repo, record, capsys
):
    (repo / "src" / "Service.java").write_text(
        "class Service { int x; }\n", encoding="utf-8"
    )
    code, out = verify(repo, record, capsys)
    assert code == 1
    assert out.splitlines() == [
        (
            "hard error: src/Service.java: changed during the run. "
            "Restore it: git checkout -- src/Service.java"
        )
    ]


def test_a_deleted_file_is_a_hard_error_with_the_restore_command(repo, record, capsys):
    (repo / "pipeline.yml").unlink()
    code, out = verify(repo, record, capsys)
    assert code == 1
    assert (
        "pipeline.yml: deleted during the run. Restore it: git checkout -- pipeline.yml"
        in out
    )


def test_a_new_file_the_skill_did_not_generate_is_a_hard_error(repo, record, capsys):
    (repo / "src" / "Hook.java").write_text("class Hook {}\n", encoding="utf-8")
    code, out = verify(repo, record, capsys)
    assert code == 1
    assert "src/Hook.java: added during the run. Remove it: rm -- src/Hook.java" in out


def test_a_path_with_a_space_is_quoted_in_the_restore_command(repo, capsys):
    odd = repo / "my file.txt"
    odd.write_text("a\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "odd")
    rec = record_at(repo)
    odd.write_text("b\n", encoding="utf-8")
    _, out = verify(repo, rec, capsys)
    assert "git checkout -- 'my file.txt'" in out


@pytest.mark.parametrize("char", ["\u202e", "\u2028", "\x85", "\u200b"])
def test_a_path_with_a_bidi_or_separator_character_is_shown_escaped_with_no_command(
    repo, capsys, char
):
    rec = record_at(repo)
    name = f"a{char}b.txt"
    (repo / name).write_text("x\n", encoding="utf-8")
    code, out = verify(repo, rec, capsys)
    assert code == 1
    assert out == f"hard error: {name!a}: added during the run. Fix it by hand.\n"


def test_a_path_with_a_newline_cannot_forge_a_line_of_output(repo, capsys):
    rec = record_at(repo)
    (repo / "a\nhard error: forged").write_text("x\n", encoding="utf-8")
    _, out = verify(repo, rec, capsys)
    assert len(out.splitlines()) == 1
    assert "\\n" in out
    assert "rm --" not in out


def test_an_untracked_file_that_changes_gets_no_git_restore_command(repo, capsys):
    (repo / "notes.txt").write_text("a\n", encoding="utf-8")
    rec = record_at(repo)
    (repo / "notes.txt").write_text("b\n", encoding="utf-8")
    _, out = verify(repo, rec, capsys)
    assert "notes.txt: changed during the run. Git cannot restore it." in out
    assert "checkout" not in out


def test_a_tracked_file_with_uncommitted_edits_gets_no_git_restore_command(
    repo, capsys
):
    path = repo / "src" / "Service.java"
    path.write_text("class Service { int mine; }\n", encoding="utf-8")
    rec = record_at(repo)
    path.write_text("class Service { int hook; }\n", encoding="utf-8")
    _, out = verify(repo, rec, capsys)
    assert "Git cannot restore it." in out
    assert "checkout" not in out


def test_a_deleted_untracked_file_is_reported_as_deleted(repo, capsys):
    (repo / "notes.txt").write_text("a\n", encoding="utf-8")
    rec = record_at(repo)
    (repo / "notes.txt").unlink()
    _, out = verify(repo, rec, capsys)
    assert "notes.txt: deleted during the run. Git cannot restore it." in out


def generated_roots(*names: str) -> list[str]:
    return [part for name in names for part in ("--generated-root", name)]


def test_a_new_generated_file_under_a_generated_root_is_not_a_violation(
    repo, record, capsys
):
    (repo / "src" / "OrdersContractTest.java").write_text(
        stamp("// body\n", "// {}"), encoding="utf-8"
    )
    assert verify(repo, record, capsys, *generated_roots("src")) == (0, "")


def test_a_new_generated_file_outside_every_generated_root_is_a_violation(
    repo, record, capsys
):
    (repo / "src" / "OrdersContractTest.java").write_text(
        stamp("// body\n", "// {}"), encoding="utf-8"
    )
    code, out = verify(repo, record, capsys, *generated_roots("test"))
    assert code == 1
    assert "src/OrdersContractTest.java: added during the run" in out


PIPELINE_FILES = [
    ".github/workflows/ci.yml",
    ".github/actions/setup/action.yml",
    ".gitlab-ci.yml",
    "Jenkinsfile",
    "azure-pipelines.yml",
    "azure-pipelines.yaml",
    ".circleci/config.yml",
    ".buildkite/pipeline.yml",
    "bitbucket-pipelines.yml",
    ".travis.yml",
    ".drone.yml",
    ".gitlab/ci/deploy.yml",
]


@pytest.mark.parametrize("pipeline", PIPELINE_FILES)
def test_a_new_pipeline_file_with_a_valid_header_is_a_violation_even_under_a_root(
    repo, record, capsys, pipeline
):
    path = repo / "src" / pipeline
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stamp("steps: []\n", "# {}"), encoding="utf-8")
    code, out = verify(repo, record, capsys, *generated_roots("src"))
    assert code == 1
    assert f"src/{pipeline}: added during the run" in out


@pytest.mark.parametrize("pipeline", PIPELINE_FILES)
def test_a_pipeline_file_is_a_violation_even_when_the_path_is_allowed(
    repo, record, capsys, pipeline
):
    path = repo / pipeline
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("steps: []\n", encoding="utf-8")
    code, out = verify(repo, record, capsys, *allow(pipeline))
    assert code == 1
    assert f"{pipeline}: added during the run" in out


@pytest.mark.parametrize(
    "root",
    [
        ".github",
        ".github/workflows",
        ".circleci",
        ".buildkite",
        ".gitlab",
        ".gitlab/ci",
    ],
)
def test_a_generated_root_that_is_or_sits_under_a_pipeline_directory_is_a_fault(
    repo, record, capsys, root
):
    assert (
        main(["tree", "verify", str(repo), str(record), "--generated-root", root]) == 2
    )
    assert "generated-root" in capsys.readouterr().err


def test_a_changed_pipeline_file_that_is_restamped_is_a_violation(repo, capsys):
    path = repo / ".gitlab-ci.yml"
    path.write_text(stamp("a: 1\n", "# {}"), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "ci")
    rec = record_at(repo)
    path.write_text(stamp("a: 2\n", "# {}"), encoding="utf-8")
    code, out = verify(repo, rec, capsys, *generated_roots("src"))
    assert code == 1
    assert ".gitlab-ci.yml: changed during the run" in out


@pytest.mark.parametrize("root", [".", "", "..", "../x", "src/.."])
def test_a_generated_root_that_covers_the_whole_repo_is_a_fault(
    repo, record, capsys, root
):
    assert (
        main(["tree", "verify", str(repo), str(record), "--generated-root", root]) == 2
    )
    assert "generated-root" in capsys.readouterr().err


def test_a_generated_file_that_the_skill_updates_is_not_a_violation(repo, capsys):
    path = repo / "src" / "OrdersContractTest.java"
    path.write_text(stamp("// body\n", "// {}"), encoding="utf-8")
    rec = record_at(repo)
    path.write_text(stamp("// new body\n", "// {}"), encoding="utf-8")
    assert verify(repo, rec, capsys, *generated_roots("src")) == (0, "")


def test_a_hand_edited_generated_file_that_changes_is_a_violation(repo, capsys):
    path = repo / "src" / "OrdersContractTest.java"
    path.write_text(stamp("// body\n", "// {}"), encoding="utf-8")
    rec = record_at(repo)
    path.write_text(
        path.read_text(encoding="utf-8") + "// hand edit\n", encoding="utf-8"
    )
    code, out = verify(repo, rec, capsys)
    assert code == 1
    assert "OrdersContractTest.java: changed during the run" in out


def test_a_hand_written_file_that_is_overwritten_and_stamped_is_a_violation(
    repo, record, capsys
):
    (repo / "src" / "Service.java").write_text(
        stamp("class Service { int x; }\n", "// {}"), encoding="utf-8"
    )
    code, out = verify(repo, record, capsys)
    assert code == 1
    assert "src/Service.java: changed during the run" in out


def test_a_hand_edited_generated_file_that_is_rewritten_and_stamped_is_a_violation(
    repo, capsys
):
    path = repo / "src" / "OrdersContractTest.java"
    path.write_text(stamp("// body\n", "// {}") + "// hand edit\n", encoding="utf-8")
    rec = record_at(repo)
    path.write_text(stamp("// regenerated\n", "// {}"), encoding="utf-8")
    code, out = verify(repo, rec, capsys)
    assert code == 1
    assert "OrdersContractTest.java: changed during the run" in out


def test_an_allowed_path_may_change(repo, record, capsys):
    log = repo / ".claude" / "metrics" / "config-changelog.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("{}\n", encoding="utf-8")
    allowed = ".claude/metrics/config-changelog.jsonl"
    assert verify(repo, record, capsys, *allow(allowed)) == (0, "")
    assert verify(repo, record, capsys)[0] == 1


def test_every_repeated_allow_flag_counts(repo, record, capsys):
    (repo / "pipeline.yml").write_text("steps: [a]\n", encoding="utf-8")
    (repo / "src" / "Service.java").write_text("class S {}\n", encoding="utf-8")
    both = allow("pipeline.yml", "src/Service.java")
    assert verify(repo, record, capsys, *both) == (0, "")
    assert verify(repo, record, capsys, *allow("pipeline.yml"))[0] == 1


def test_an_allowed_path_may_be_spelled_with_a_dot_prefix_or_absolute(
    repo, record, capsys
):
    (repo / "pipeline.yml").write_text("steps: [a]\n", encoding="utf-8")
    (repo / "src" / "Service.java").write_text("class S {}\n", encoding="utf-8")
    spelled = allow("./pipeline.yml", str(repo / "src" / "Service.java"))
    assert verify(repo, record, capsys, *spelled) == (0, "")


# --- the always-allowed files of the write boundary --------------------------

AUDIT_LOG = ".claude/metrics/config-changelog.jsonl"


def always_allowed(report_text: str) -> list[str]:
    """The paths of the Write boundary table, as the skill passes them to `--allow`."""
    rows = table_rows(h2_section(report_text, "Write boundary"))
    return [row["Always-allowed file"].strip("`") for row in rows]


def touch(repo: Path, name: str, text: str = "{}\n") -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_write_boundary_table_lists_the_audit_log_and_the_preference_file(
    report_text,
):
    assert always_allowed(report_text) == [AUDIT_LOG, PREFERENCES_PATH]


def test_each_always_allowed_path_is_defined_once_in_the_write_boundary(report_text):
    boundary = h2_section(report_text, "Write boundary")
    assert [boundary.count(path) for path in always_allowed(report_text)] == [1, 1]


def test_the_skill_constraint_names_each_file_the_write_boundary_allows(
    report_text, skill_text
):
    constraint = next(
        line for line in skill_text.splitlines() if line.startswith("- Write only")
    )
    assert PREFERENCES_PATH in constraint
    assert "audit entry" in constraint


@pytest.mark.parametrize("written", ["before the record", "after the record"])
def test_the_preference_file_passes_the_check_with_the_allow_in_either_order(
    repo, capsys, report_text, written
):
    if written == "before the record":
        touch(repo, PREFERENCES_PATH, '{"version": 1}\n')
    rec = record_at(repo)
    touch(repo, PREFERENCES_PATH, '{"version": 1, "stack": "node"}\n')
    touch(repo, AUDIT_LOG)
    code, out = verify(repo, rec, capsys, *allow(*always_allowed(report_text)))
    assert (code, out) == (0, "")


def test_the_preference_file_written_before_the_record_needs_no_allow_if_unchanged(
    repo, capsys
):
    touch(repo, PREFERENCES_PATH)
    rec = record_at(repo)
    assert verify(repo, rec, capsys) == (0, "")


def test_a_new_preference_file_is_a_hard_error_without_the_allow(repo, record, capsys):
    touch(repo, PREFERENCES_PATH)
    code, out = verify(repo, record, capsys, *allow(AUDIT_LOG))
    assert code == 1
    assert f"{PREFERENCES_PATH}: added during the run" in out


@pytest.mark.parametrize(
    "other",
    [
        ".claude/other.json",
        ".claude/contract-testing-preferences.json.bak",
        "contract-testing-preferences.json",
        ".claude/settings.json",
    ],
)
def test_any_other_new_file_fails_even_with_every_always_allowed_path(
    repo, record, capsys, report_text, other
):
    touch(repo, PREFERENCES_PATH)
    touch(repo, other)
    code, out = verify(repo, record, capsys, *allow(*always_allowed(report_text)))
    assert code == 1
    assert out.splitlines() == [
        f"hard error: {other}: added during the run. Remove it: rm -- {other}"
    ]


def test_an_allow_list_without_the_preference_row_fails_the_check(
    repo, record, capsys, report_text
):
    touch(repo, PREFERENCES_PATH)
    seeded = [path for path in always_allowed(report_text) if path != PREFERENCES_PATH]
    code, out = verify(repo, record, capsys, *allow(*seeded))
    assert code == 1
    assert PREFERENCES_PATH in out


def test_the_preference_allow_never_lets_a_pipeline_file_through(
    repo, record, capsys, report_text
):
    touch(repo, PREFERENCES_PATH)
    touch(repo, ".github/workflows/ci.yml", "steps: []\n")
    code, out = verify(repo, record, capsys, *allow(*always_allowed(report_text)))
    assert code == 1
    assert ".github/workflows/ci.yml: added during the run" in out


def test_a_record_outside_an_ignored_directory_is_not_reported_as_added(
    repo, tmp_path, capsys
):
    rec = record_at(repo, repo / "tree-hashes.json")
    assert verify(repo, rec, capsys) == (0, "")


def test_a_symbolic_link_that_is_retargeted_is_a_violation(repo, capsys):
    link = repo / "current"
    link.symlink_to("src")
    git(repo, "add", "-A")
    rec = record_at(repo)
    link.unlink()
    link.symlink_to("target")
    code, out = verify(repo, rec, capsys)
    assert code == 1
    assert "current: changed during the run" in out


def test_a_symbolic_link_to_a_file_outside_the_repo_is_never_read(
    repo, tmp_path, capsys
):
    outside = tmp_path / "outside.txt"
    outside.write_text("one\n", encoding="utf-8")
    (repo / "outside-link").symlink_to(outside)
    rec = record_at(repo)
    outside.write_text("two\n", encoding="utf-8")
    assert verify(repo, rec, capsys) == (0, "")


def test_an_interrupted_run_with_an_unchanged_tree_reports_it_verified(
    repo, record, capsys
):
    (record.parent / "OrdersContractTest.java").write_text("half", encoding="utf-8")
    code, out = verify(repo, record, capsys, "--interrupted")
    assert (code, out.splitlines()) == (0, [INTERRUPTED_CLEAN])


def test_an_interrupted_run_that_left_a_changed_file_names_it_without_a_restore_command(
    repo, record, capsys
):
    (repo / "src" / "Service.java").write_text("mutated\n", encoding="utf-8")
    code, out = verify(repo, record, capsys, "--interrupted")
    assert code == 1
    assert "src/Service.java: changed since the interrupted run" in out
    assert INTERRUPTED_CLEAN not in out


@pytest.mark.parametrize("content", ["", "{", "[]", '"x"', '{"a": "b"}', '{"a": {}}'])
def test_a_malformed_record_is_a_fault_not_a_hard_error(
    repo, tmp_path, capsys, content
):
    bad = tmp_path / "bad.json"
    bad.write_text(content, encoding="utf-8")
    assert main(["tree", "verify", str(repo), str(bad)]) == 2
    assert capsys.readouterr().err.startswith("contract_report: ")


def test_a_missing_record_is_a_fault(repo, tmp_path, capsys):
    assert main(["tree", "verify", str(repo), str(tmp_path / "none.json")]) == 2
    assert "contract_report:" in capsys.readouterr().err


def test_a_root_that_is_not_a_git_repo_is_a_fault(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    plain = tmp_path / "plain"
    plain.mkdir()
    assert main(["tree", "record", str(plain), str(tmp_path / "r.json")]) == 2
    assert "contract_report:" in capsys.readouterr().err


def test_a_record_is_never_written_through_a_symbolic_link(repo, tmp_path, capsys):
    target = tmp_path / "elsewhere.json"
    link = tmp_path / "link.json"
    link.symlink_to(target)
    assert main(["tree", "record", str(repo), str(link)]) == 2
    assert not target.exists()


def test_a_file_is_never_stamped_through_a_symbolic_link(tmp_path, capsys):
    target = tmp_path / "real.py"
    target.write_text("body\n", encoding="utf-8")
    link = tmp_path / "link.py"
    link.symlink_to(target)
    assert main(["stamp", str(link), "--comment", "# {}"]) == 2
    assert target.read_text(encoding="utf-8") == "body\n"


# --- removing the scratch directory ----------------------------------------


def scratch_remove(repo: Path, path: Path) -> int:
    return main(["scratch", "remove", str(repo), str(path)])


def test_the_scratch_directory_is_removed_with_its_contents(repo, record):
    scratch = record.parent
    (scratch / "copy.java").write_text("x", encoding="utf-8")
    assert scratch_remove(repo, scratch) == 0
    assert not scratch.exists()


def test_a_missing_scratch_directory_is_already_removed(repo):
    assert scratch_remove(repo, repo / "target" / "contract-testing-scratch") == 0


@pytest.mark.parametrize(
    "relative",
    ["target", ".", "src", "target/other-scratch"],
)
def test_a_directory_that_is_not_the_scratch_directory_is_never_removed(repo, relative):
    victim = repo / relative
    victim.mkdir(exist_ok=True)
    assert scratch_remove(repo, victim) == 2
    assert victim.is_dir()


def test_a_scratch_directory_that_git_does_not_ignore_is_never_removed(repo):
    unignored = repo / "src" / "contract-testing-scratch"
    unignored.mkdir()
    (unignored / "keep.txt").write_text("x", encoding="utf-8")
    assert scratch_remove(repo, unignored) == 2
    assert (unignored / "keep.txt").exists()


def test_a_symbolic_link_named_like_the_scratch_directory_is_never_followed(
    repo, tmp_path
):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.txt").write_text("x", encoding="utf-8")
    link = repo / "target" / "contract-testing-scratch"
    link.symlink_to(victim)
    assert scratch_remove(repo, link) == 2
    assert (victim / "keep.txt").exists()


def test_a_scratch_directory_outside_the_repo_is_never_removed(repo, tmp_path):
    outside = tmp_path / "contract-testing-scratch"
    outside.mkdir()
    assert scratch_remove(repo, outside) == 2
    assert outside.is_dir()


def test_a_symbolic_link_at_a_guessable_temporary_path_is_never_written_through(
    repo,
):
    victim = repo.parent / "victim.txt"
    victim.write_text("keep", encoding="utf-8")
    scratch = repo / "target" / "contract-testing-scratch"
    scratch.mkdir()
    (scratch / "tree-hashes.json.tmp").symlink_to(victim)
    assert main(["tree", "record", str(repo), str(scratch / "tree-hashes.json")]) == 0
    assert victim.read_text(encoding="utf-8") == "keep"
    assert (scratch / "tree-hashes.json").is_file()


def test_a_failed_record_write_leaves_no_temporary_file(repo, capsys):
    scratch = repo / "target" / "contract-testing-scratch"
    blocker = scratch / "tree-hashes.json"
    blocker.mkdir(parents=True)
    assert main(["tree", "record", str(repo), str(blocker)]) == 2
    assert list(scratch.iterdir()) == [blocker]


def test_two_records_made_at_once_do_not_share_a_temporary_file(repo):
    scratch = repo / "target" / "contract-testing-scratch"
    paths = [scratch / f"tree-hashes-{n}.json" for n in range(3)]
    assert [main(["tree", "record", str(repo), str(p)]) for p in paths] == [0, 0, 0]
    assert sorted(p.name for p in scratch.iterdir()) == [p.name for p in paths]


# --- the small commands ----------------------------------------------------


def test_the_result_command_prints_the_rolled_up_result_line(capsys):
    assert main(["result", "verified", "not-run"]) == 0
    assert capsys.readouterr().out == "contract-testing-result: not-run\n"


def test_the_result_command_gives_a_changed_tree_the_failed_line(capsys):
    assert main(["result", "verified", TREE_CHANGED]) == 0
    assert capsys.readouterr().out == "contract-testing-result: failed\n"


def test_the_result_command_rejects_an_unknown_status(capsys):
    assert main(["result", "passing"]) == 2
    assert "unknown status" in capsys.readouterr().err


def test_the_stamp_and_state_commands_round_trip_a_file(tmp_path, capsys):
    path = tmp_path / "t.py"
    path.write_text("body\n", encoding="utf-8")
    assert main(["state", str(path)]) == 0
    assert main(["stamp", str(path), "--comment", "# {}"]) == 0
    assert main(["state", str(path)]) == 0
    assert capsys.readouterr().out.split() == ["foreign", "own"]


def test_the_stamp_command_keeps_the_line_endings_of_a_file(tmp_path):
    path = tmp_path / "t.py"
    path.write_bytes(b"one\r\ntwo\r\n")
    assert main(["stamp", str(path), "--comment", "# {}"]) == 0
    assert path.read_bytes().count(b"\r\n") == 3


@pytest.mark.parametrize("template", ["#", "# {} {}"])
def test_the_stamp_command_rejects_a_template_without_exactly_one_placeholder(
    tmp_path, template
):
    path = tmp_path / "t.py"
    path.write_text("body\n", encoding="utf-8")
    assert main(["stamp", str(path), "--comment", template]) == 2


# --- the spec patch and the write boundary -------------------------------------

SEEDED_SPEC = Path(__file__).parent / "fixtures" / "contract_testing" / "spec-patch"
SPEC = "openapi.json"
PATCH = patch_name(SPEC)
SEEDED_TEXT = (SEEDED_SPEC / SPEC).read_text(encoding="utf-8")


@pytest.fixture
def spec_repo(repo):
    (repo / SPEC).write_text(SEEDED_TEXT, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "spec")
    return repo


def patch_flow(repo: Path, report_text: str, answer, **kwargs):
    """The spec-patch flow with every always-allowed file passed, as the write
    boundary says."""
    return run_flow(
        repo,
        SPEC,
        lambda prompt: answer,
        scratch=repo / "target" / "contract-testing-scratch",
        always_allowed=always_allowed(report_text),
        **kwargs,
    )


def test_an_approved_apply_passes_the_tree_check_with_the_patch_and_spec_allows(
    spec_repo, report_text
):
    result = patch_flow(spec_repo, report_text, "apply")
    assert (result.allowed, result.tree_code) == ([PATCH, SPEC], 0)
    assert result.output[-1] == f"{RESULT_PREFIX}blocked"


@pytest.mark.parametrize(
    ("answer", "unattended"),
    [("decline", False), ("apply it", False), (None, False), ("apply", True)],
)
def test_a_run_that_is_not_approved_never_passes_the_spec_allow(
    spec_repo, report_text, answer, unattended
):
    result = patch_flow(spec_repo, report_text, answer, unattended=unattended)
    assert result.allowed == [PATCH]
    assert result.tree_code == 0
    assert (spec_repo / SPEC).read_text(encoding="utf-8") == SEEDED_TEXT


def test_a_flow_that_approves_an_unattended_run_passes_the_spec_allow_and_is_caught(
    spec_repo, report_text
):
    result = patch_flow(
        spec_repo, report_text, None, unattended=True, policy=lambda answer: APPLY
    )
    assert SPEC in result.allowed


def test_the_patch_file_needs_its_allow(spec_repo, capsys):
    rec = record_at(spec_repo)
    touch(spec_repo, PATCH, "patch\n")
    code, out = verify(spec_repo, rec, capsys)
    assert (code, out) == (
        1,
        f"hard error: {PATCH}: added during the run. Remove it: rm -- {PATCH}\n",
    )
    assert verify(spec_repo, rec, capsys, *allow(PATCH)) == (0, "")


def test_the_spec_edit_needs_its_allow_even_when_the_patch_is_allowed(
    spec_repo, capsys
):
    rec = record_at(spec_repo)
    touch(spec_repo, PATCH, "patch\n")
    (spec_repo / SPEC).write_text(SEEDED_TEXT + " ", encoding="utf-8")
    code, out = verify(spec_repo, rec, capsys, *allow(PATCH))
    assert code == 1
    assert f"{SPEC}: changed during the run" in out
    assert verify(spec_repo, rec, capsys, *allow(PATCH, SPEC)) == (0, "")


def test_any_other_edit_fails_even_with_the_patch_and_the_spec_allowed(
    spec_repo, report_text
):
    def edit_then_approve(prompt: str) -> str:
        touch(spec_repo, "src/Service.java", "class Service { int x; }\n")
        return "apply"

    result = run_flow(
        spec_repo,
        SPEC,
        edit_then_approve,
        scratch=spec_repo / "target" / "contract-testing-scratch",
        always_allowed=always_allowed(report_text),
    )
    assert result.allowed == [PATCH, SPEC]
    assert result.tree_code == 1
    assert "src/Service.java: changed during the run" in result.tree_output
    assert result.output[-1] == f"{RESULT_PREFIX}failed"


def test_the_patch_allow_never_lets_a_pipeline_file_through(spec_repo, capsys):
    rec = record_at(spec_repo)
    touch(spec_repo, PATCH, "patch\n")
    touch(spec_repo, ".github/workflows/ci.yml", "steps: []\n")
    code, out = verify(spec_repo, rec, capsys, *allow(PATCH, SPEC))
    assert code == 1
    assert ".github/workflows/ci.yml: added during the run" in out
