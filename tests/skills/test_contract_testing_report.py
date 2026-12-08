"""contract-testing/references/report-and-rerun.md and the shipped
`contract_report` script: the status table, the layout order, the result
rollup, the coverage reasons, the generated-file header, the write boundary,
and the rerun rules. The script tests run real git repos in a temp directory.
No test starts a container."""

from __future__ import annotations

import itertools
import re
import shlex
import subprocess
from pathlib import Path

import pytest
from contract_report import (
    HEADER_MARKER,
    RESULT_PREFIX,
    TEST_STATUSES,
    TREE_CHANGED,
    main,
    rollup,
    split_header,
    stamp,
    state,
)
from skill_doc_helpers import (
    PLUGIN_ROOT,
    fenced_blocks,
    h2_section,
    section,
    table_rows,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
REPORT_FILE = SKILL_DIR / "references" / "report-and-rerun.md"

STATUS_ORDER = ["verified", "vacuous", "contract-violation", "setup-error", "not-run"]
LAYOUT_ORDER = [
    "Verdict",
    "Status table",
    "Coverage",
    "Orphans and drafts",
    "Edited, not updated",
    "Pipeline commands",
    "Result line",
]
UNCOVERED_REASONS = [
    "no examples",
    "unsupported artifact type",
    "runner not available for the stack",
    "write operation excluded",
    "tool missing",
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
# Slice 3's "The result line follows the worst test status" outline rows.
OUTLINE_ROWS = [
    (["verified", "verified"], "passed"),
    (["verified", "vacuous"], "failed"),
    (["verified", "contract-violation"], "failed"),
    (["verified", "setup-error"], "failed"),
    (["verified", "not-run"], "not-run"),
    (["setup-error", "not-run"], "failed"),
]
SETUP_CAUSES = ["Image pull fails", "Port in use", "Container start timeout"]
PLACEHOLDER = re.compile(r"<(?:target|component|image|port|container)>")
RESULT_CELL = re.compile(r"`contract-testing-result: ([^`]+)`")
CODE_SPAN = re.compile(r"`([^`]+)`")
SCRIPT_COMMAND = re.compile(r"contract_report\.py (\w+)")
DOC_LINK = re.compile(r"\]\((?:[\w./-]*report-and-rerun\.md)?#([\w-]+)\)")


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
    listed = [t for row in rows for t in sorted(tokens(row["Statuses that give it"]))]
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
        if tokens(row["Statuses that give it"]) & seen:
            return row["Result"].strip("`")
    raise ValueError(f"no row matches {statuses}")


def rule_statuses(report_text: str) -> list[str]:
    """The status that each numbered rule of the Statuses section ends with: the
    last code span of the rule."""
    rules = re.findall(
        r"^\d+\. (.+)$", h2_section(report_text, "Statuses"), re.MULTILINE
    )
    return [CODE_SPAN.findall(rule)[-1] for rule in rules]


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


def test_a_mutation_that_stops_on_the_wrong_check_is_a_setup_error_not_vacuous(
    report_text,
):
    rule = next(
        line
        for line in h2_section(report_text, "Statuses").splitlines()
        if "other than the expected one" in line
    )
    assert CODE_SPAN.findall(rule)[-1] == "setup-error"


# --- the layout -------------------------------------------------------------


# contract-pin: schema-field: report section order
def test_layout_lists_the_sections_in_order_with_the_result_line_last(report_text):
    rows = table_rows(h2_section(report_text, "Layout"))
    assert [row["Section"] for row in rows] == LAYOUT_ORDER
    assert [row["Order"] for row in rows] == [str(n) for n in range(1, 8)]


def test_layout_puts_pipeline_commands_after_every_report_section(report_text):
    sections = [r["Section"] for r in table_rows(h2_section(report_text, "Layout"))]
    assert sections.index("Pipeline commands") == len(sections) - 2


# --- the rollup -------------------------------------------------------------


def test_rollup_table_splits_every_status_between_its_rows(report_text):
    assert result_table_problems(result_table(report_text)) == []


# contract-pin: schema-field: rollup precedence
def test_rollup_precedence_is_failed_then_not_run_then_passed(report_text):
    rows = result_table(report_text)
    assert [row["Result"].strip("`") for row in rows] == PRECEDENCE


@pytest.mark.parametrize(("statuses", "expected"), OUTLINE_ROWS)
def test_rollup_table_gives_each_outline_row_its_result(
    report_text, statuses, expected
):
    assert evaluate(result_table(report_text), statuses) == expected


def test_rollup_table_gives_no_tests_the_not_run_result(report_text):
    assert evaluate(result_table(report_text), []) == "not-run"


def test_rollup_table_gives_a_changed_tree_the_failed_result(report_text):
    assert evaluate(result_table(report_text), ["verified", TREE_CHANGED]) == "failed"


def reversed_rows(report_text: str) -> list[dict[str, str]]:
    return list(reversed(result_table(report_text)))


def test_a_table_with_passed_first_gives_a_vacuous_run_the_passed_result(report_text):
    flipped = reversed_rows(report_text)
    assert evaluate(flipped, ["verified", "vacuous"]) != "failed"


def test_a_reversed_table_fails_the_order_check(report_text):
    flipped = reversed_rows(report_text)
    assert result_table_problems(flipped) == [
        f"orders {[r['Order'] for r in flipped]} are not 1..3"
    ]


def test_table_check_flags_a_status_missing_from_every_row(report_text):
    rows = result_table(report_text)
    rows[0] = {
        **rows[0],
        "Statuses that give it": "`vacuous`, `setup-error`, `tree-changed`",
    }
    assert result_table_problems(rows) == ["missing ['contract-violation'], extra []"]


def test_table_check_flags_a_status_listed_in_two_rows(report_text):
    rows = result_table(report_text)
    rows[2] = {**rows[2], "Statuses that give it": "`verified`, `not-run`"}
    assert result_table_problems(rows) == [
        "token listed twice in "
        + str(sorted(t for r in rows for t in tokens(r["Statuses that give it"])))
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


# contract-pin: schema-field: the five uncovered reasons
def test_uncovered_reasons_are_exactly_the_five_of_the_coverage_scenario(report_text):
    assert uncovered_problems(table_rows(h2_section(report_text, "Coverage"))) == []


@pytest.mark.parametrize(
    ("reasons", "expected"),
    [
        (UNCOVERED_REASONS, []),
        (
            UNCOVERED_REASONS[:4],
            [f"reasons {UNCOVERED_REASONS[:4]} differ from {UNCOVERED_REASONS}"],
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


def test_every_script_command_the_doc_names_exists(report_text):
    from skill_doc_helpers import help_text

    named = set(SCRIPT_COMMAND.findall(report_text))
    help_output = help_text("skills/contract-testing/scripts/contract_report.py")
    assert named
    assert [name for name in named if name not in help_output] == []


def test_every_link_into_report_and_rerun_resolves_to_a_heading(report_text):
    known = anchors(report_text)
    broken = {}
    for path in sorted(SKILL_DIR.rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for name in DOC_LINK.findall(text):
            if path != REPORT_FILE and f"report-and-rerun.md#{name}" not in text:
                continue
            if name not in known:
                broken.setdefault(path.name, []).append(name)
    assert broken == {}


def test_skill_links_the_boundary_statuses_layout_result_and_reruns(skill_text):
    linked = set(DOC_LINK.findall(skill_text))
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


def test_the_header_names_the_hash_of_the_body_below_it():
    digest, body = split_header(stamped())
    assert body == BODY
    assert digest is not None
    assert state(stamped(comment="<!-- {} -->")) == "own"


# --- the tree check against real git repos ---------------------------------


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    (root / ".gitignore").write_text("target/\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "Service.java").write_text("class Service {}\n", encoding="utf-8")
    (root / "pipeline.yml").write_text("steps: []\n", encoding="utf-8")
    (root / "target").mkdir()
    (root / "target" / "out.class").write_text("bytes", encoding="utf-8")
    git(root, "add", "-A")
    return root


@pytest.fixture
def record(repo):
    path = repo / "target" / "contract-testing-scratch" / "tree-hashes.json"
    assert main(["tree", "record", str(repo), str(path)]) == 0
    return path


def verify(repo: Path, record: Path, capsys, *allow: str) -> tuple[int, str]:
    capsys.readouterr()
    args = ["tree", "verify", str(repo), str(record)]
    for name in allow:
        args += ["--allow", name]
    code = main(args)
    return code, capsys.readouterr().out


def test_an_untouched_tree_verifies(repo, record, capsys):
    assert verify(repo, record, capsys) == (0, "")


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
    rec = repo / "target" / "rec.json"
    assert main(["tree", "record", str(repo), str(rec)]) == 0
    odd.write_text("b\n", encoding="utf-8")
    _, out = verify(repo, rec, capsys)
    assert f"git checkout -- {shlex.quote('my file.txt')}" in out


def test_a_generated_file_that_changes_is_not_a_violation(repo, record, capsys):
    (repo / "src" / "OrdersContractTest.java").write_text(
        stamp("// body\n", "// {}"), encoding="utf-8"
    )
    assert verify(repo, record, capsys) == (0, "")


def test_a_hand_edited_generated_file_that_changes_is_a_violation(repo, capsys):
    path = repo / "src" / "OrdersContractTest.java"
    path.write_text(stamp("// body\n", "// {}"), encoding="utf-8")
    git(repo, "add", "-A")
    rec = repo / "target" / "rec.json"
    assert main(["tree", "record", str(repo), str(rec)]) == 0
    path.write_text(
        path.read_text(encoding="utf-8") + "// hand edit\n", encoding="utf-8"
    )
    code, out = verify(repo, rec, capsys)
    assert code == 1
    assert "OrdersContractTest.java: changed during the run" in out


def test_an_allowed_path_may_change(repo, record, capsys):
    log = repo / ".claude" / "metrics" / "config-changelog.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("{}\n", encoding="utf-8")
    allowed = ".claude/metrics/config-changelog.jsonl"
    assert verify(repo, record, capsys, allowed) == (0, "")
    assert verify(repo, record, capsys)[0] == 1


def test_an_interrupted_run_is_checked_from_its_record_before_the_scratch_is_removed(
    repo, record, capsys
):
    scratch = record.parent
    (scratch / "OrdersContractTest.java").write_text("half-mutated", encoding="utf-8")
    code, out = verify(repo, record, capsys)
    assert (code, out) == (0, "")
    for child in scratch.iterdir():
        child.unlink()
    scratch.rmdir()
    assert not scratch.exists()


def test_an_interrupted_run_that_changed_a_file_is_a_hard_error_at_the_next_start(
    repo, record, capsys
):
    (repo / "src" / "Service.java").write_text("mutated\n", encoding="utf-8")
    code, out = verify(repo, record, capsys)
    assert code == 1
    assert "git checkout -- src/Service.java" in out


def test_a_hard_error_makes_the_last_line_failed(repo, record, capsys):
    (repo / "src" / "Service.java").write_text("mutated\n", encoding="utf-8")
    assert verify(repo, record, capsys)[0] == 1
    assert main(["result", "verified", TREE_CHANGED]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "contract-testing-result: failed"


def test_the_result_command_prints_the_rolled_up_result_line(capsys):
    assert main(["result", "verified", "not-run"]) == 0
    assert capsys.readouterr().out == "contract-testing-result: not-run\n"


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


def test_the_stamp_command_rejects_a_template_without_a_placeholder(tmp_path):
    path = tmp_path / "t.py"
    path.write_text("body\n", encoding="utf-8")
    assert main(["stamp", str(path), "--comment", "#"]) == 2
