"""The Checklist coverage section of the contract-testing report and the shipped
`checklist_coverage` script that computes its rows.

Each scenario runs the real script on a small fixture checklist and compares its
output with a literal oracle written by hand. The seeded-bad runners at the end
prove that each check can fail. No test starts a container."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    h2_section,
    section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

import checklist_coverage
from checklist_parser import load_checklist
from contract_report import main as report_main
from contract_report import rollup

FIXTURES = (
    Path(__file__).parent / "fixtures" / "contract_testing" / "checklist-coverage"
)
CHECKLIST = FIXTURES / "checklist.md"
PROFILE = FIXTURES / "profile.md"
DAMAGED = FIXTURES / "damaged-checklist.md"


def run_script(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    protocol: str,
    roles: list[str],
    tests: list[dict[str, object]],
    skipped: list[str] | None = None,
    checklist: Path = CHECKLIST,
) -> tuple[int, str, str]:
    """Run the script's command line; return the exit code, stdout, stderr."""
    tests_file = tmp_path / "tests.json"
    tests_file.write_text(json.dumps(tests), encoding="utf-8")
    argv = [
        "--checklist",
        str(checklist),
        "--profile",
        str(PROFILE),
        "--protocol",
        protocol,
        "--tests",
        str(tests_file),
    ]
    for role in roles:
        argv += ["--role", role]
    for test_type in skipped or []:
        argv += ["--skipped-type", test_type]
    code = checklist_coverage.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


ASYNCAPI_ORACLE = """\
Checklist coverage: covered 1, not applicable 0, gap 2
| ID | Item | Value | Evidence |
| --- | --- | --- | --- |
| core-02 | Provider serves contract | gap | Action: add a test or pipeline check that shows: A test calls each operation and checks the body. |
| core-03 | Contract has examples | gap | Action: add a test or pipeline check that shows: Each operation holds an example. |
| core-01 | Consumer reads only | covered (consumer test) | A test checks that expectations name only read parts. |
"""


def test_an_asyncapi_run_lists_core_items_only_with_gaps_before_covered(
    tmp_path, capsys
):
    code, out, _ = run_script(
        tmp_path,
        capsys,
        protocol="asyncapi",
        roles=["consumer", "provider"],
        tests=[{"test": "consumer test", "items": ["Consumer reads only"]}],
    )
    assert code == 0
    assert out == ASYNCAPI_ORACLE


REST_CONSUMER_ORACLE = """\
Checklist coverage: covered 1, not applicable 4, gap 1
| ID | Item | Value | Evidence |
| --- | --- | --- | --- |
| core-03 | Contract has examples | gap | Action: add a test or pipeline check that shows: Each operation holds an example. |
| rest-02 | Requests conform (C-1) | covered (client request test) | A test checks each request against the spec. |
| core-01 | Consumer reads only | not applicable (skipped by user) | A test checks that expectations name only read parts. |
| core-02 | Provider serves contract | not applicable (role not selected) | A test calls each operation and checks the body. |
| rest-01 | Responses are closed (P-2) | not applicable (role not selected) | A lint rule fails an open response schema. |
| rest-03 | Client tolerates extra field (C-3) | not applicable (skipped by user) | A test serves an extra field and expects no failure. |
"""


def test_a_consumer_only_rest_run_marks_provider_and_skipped_items_not_applicable(
    tmp_path, capsys
):
    code, out, _ = run_script(
        tmp_path,
        capsys,
        protocol="rest",
        roles=["consumer"],
        tests=[{"test": "client request test", "items": ["Requests conform"]}],
        skipped=["Consumer tolerance"],
    )
    assert code == 0
    assert out == REST_CONSUMER_ORACLE


# --- damaged input never shrinks the table -----------------------------------


def test_a_damaged_checklist_stops_the_script_with_the_item_named(tmp_path, capsys):
    code, out, err = run_script(
        tmp_path,
        capsys,
        protocol="asyncapi",
        roles=["consumer", "provider"],
        tests=[],
        checklist=DAMAGED,
    )
    assert code == 1
    assert out == ""
    assert "Provider serves contract" in err
    assert "empty" in err


@pytest.mark.parametrize(
    ("protocol", "tests", "skipped", "message"),
    [
        (
            "rest",
            [{"test": "t", "items": ["No such item"]}],
            [],
            "outside the checklist scope: ['No such item']",
        ),
        (
            "asyncapi",
            [{"test": "t", "items": ["Requests conform"]}],
            [],
            "outside the checklist scope: ['Requests conform']",
        ),
        ("rest", [], ["No such type"], "not in the profile: ['No such type']"),
    ],
)
def test_an_item_or_test_type_that_the_inputs_cannot_resolve_stops_the_script(
    tmp_path, capsys, protocol, tests, skipped, message
):
    code, out, err = run_script(
        tmp_path,
        capsys,
        protocol=protocol,
        roles=["consumer", "provider"],
        tests=tests,
        skipped=skipped,
    )
    assert (code, out) == (1, "")
    assert message in err


# --- a gap never changes the run ---------------------------------------------

STATUSES = ["verified", "verified"]
ALL_ITEMS = ["Consumer reads only", "Provider serves contract", "Contract has examples"]
GAP_TESTS = [{"test": "consumer test", "items": ["Consumer reads only"]}]
FULL_TESTS = [{"test": "all tests", "items": ALL_ITEMS}]


def summary_counts(out: str) -> dict[str, int]:
    """The counts of the first line, for example `covered 1, not applicable 0, gap 2`."""
    pairs = out.splitlines()[0].removeprefix("Checklist coverage: ").split(", ")
    return {
        label: int(count)
        for label, count in (pair.rsplit(" ", maxsplit=1) for pair in pairs)
    }


def row_values(out: str) -> list[str]:
    """The Value cell of each row, in printed order."""
    cells = [line.split(" | ") for line in out.splitlines()[3:]]
    return [row[2].split(" (")[0] for row in cells]


def report_problems(out: str, expected_gaps: int) -> list[str]:
    """Why a printed report breaks the layout rules; empty when it holds them."""
    problems = []
    values = row_values(out)
    counts = summary_counts(out)
    for label in ("covered", "not applicable", "gap"):
        if counts[label] != values.count(label):
            problems.append(f"summary {label} count differs from the rows")
    if values.count("gap") != expected_gaps:
        problems.append(f"expected {expected_gaps} gap rows, got {values.count('gap')}")
    last_gap = len(values) - 1 - values[::-1].index("gap") if "gap" in values else -1
    if "covered" in values and values.index("covered") < last_gap:
        problems.append("a covered row comes before a gap row")
    if not out.isascii() or "`" in out or "*" in out:
        problems.append("a status word is not plain text")
    for line in out.splitlines()[3:]:
        row_id, item, value, evidence = line.strip("|").split(" | ")
        if not row_id.strip() or not item.strip():
            problems.append("a row lacks its ID or its item name")
        if value == "gap" and evidence.count("Action:") != 1:
            problems.append(f"gap {item.strip()}: not one suggested action")
    return problems


def main_result(statuses: list[str]) -> str:
    """What `contract_report.py result` prints for `statuses`."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        assert report_main(["result", *statuses]) == 0
    return buffer.getvalue()


def run_problems(runner, tmp_path, capsys) -> list[str]:
    """Why a gap run differs from a no-gap run in code or result; empty when the
    two runs exit alike and the report rolls up the same statuses."""
    gap_code, gap_out, _ = runner(tmp_path, capsys, GAP_TESTS)
    full_code, full_out, _ = runner(tmp_path, capsys, FULL_TESTS)
    problems = []
    if gap_code != full_code:
        problems.append(f"exit code {gap_code} with a gap, {full_code} without")
    problems += report_problems(gap_out, expected_gaps=2) if gap_out else ["no report"]
    problems += report_problems(full_out, expected_gaps=0)
    if rollup(STATUSES) != "passed":
        problems.append("the rollup of the same statuses changed")
    return problems


def real_runner(tmp_path, capsys, tests):
    return run_script(
        tmp_path,
        capsys,
        protocol="asyncapi",
        roles=["consumer", "provider"],
        tests=tests,
    )


def failing_on_gap_runner(tmp_path, capsys, tests):
    code, out, err = real_runner(tmp_path, capsys, tests)
    return (1 if "| gap |" in out else code), out, err


def dropping_gap_runner(tmp_path, capsys, tests):
    code, out, err = real_runner(tmp_path, capsys, tests)
    kept = [line for line in out.splitlines() if "| gap |" not in line]
    return code, "\n".join(kept) + "\n", err


def covered_first_runner(tmp_path, capsys, tests):
    code, out, err = real_runner(tmp_path, capsys, tests)
    head, rows = out.splitlines()[:3], out.splitlines()[3:]
    return code, "\n".join([*head, *reversed(rows)]) + "\n", err


def emoji_runner(tmp_path, capsys, tests):
    code, out, err = real_runner(tmp_path, capsys, tests)
    return code, out.replace("| gap |", "| \u274c gap |"), err


def no_action_runner(tmp_path, capsys, tests):
    code, out, err = real_runner(tmp_path, capsys, tests)
    return code, out.replace("Action: ", ""), err


def test_a_gap_run_exits_and_rolls_up_like_a_run_without_a_gap(tmp_path, capsys):
    assert run_problems(real_runner, tmp_path, capsys) == []
    assert main_result(STATUSES) == "contract-testing-result: passed\n"


@pytest.mark.parametrize(
    ("runner", "expected"),
    [
        (failing_on_gap_runner, "exit code 1 with a gap, 0 without"),
        (dropping_gap_runner, "expected 2 gap rows, got 0"),
        (covered_first_runner, "a covered row comes before a gap row"),
        (emoji_runner, "a status word is not plain text"),
        (no_action_runner, "gap Provider serves contract: not one suggested action"),
    ],
)
def test_the_run_check_fails_a_script_that_breaks_a_layout_or_non_blocking_rule(
    tmp_path, capsys, runner, expected
):
    assert expected in run_problems(runner, tmp_path, capsys)


def test_the_coverage_script_does_not_import_the_report_script():
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1]); import checklist_coverage;"
        " print('contract_report' in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", probe, str(CONTRACT_TESTING_SCRIPTS_DIR)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "False"


# --- the shipped checklist and the shipped REST profile ----------------------

REST_PROFILE = (
    CONTRACT_TESTING_SCRIPTS_DIR.parent / "references" / "profiles" / "rest.md"
)
NO_TEST = "no generated test"


def rest_rows(
    tmp_path, capsys, tests=None, skipped=None, roles=("consumer", "provider")
) -> list[list[str]]:
    """The cells of each row of a REST run on the shipped checklist."""
    argv_tests = tmp_path / "shipped-tests.json"
    argv_tests.write_text(json.dumps(tests or []), encoding="utf-8")
    argv = ["--protocol", "rest", "--tests", str(argv_tests)]
    for role in roles:
        argv += ["--role", role]
    for test_type in skipped or []:
        argv += ["--skipped-type", test_type]
    assert checklist_coverage.main(argv) == 0
    lines = capsys.readouterr().out.splitlines()[3:]
    return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines]


def shipped_item_names() -> dict[str, str]:
    """Row ID to item name for the core and REST items, counted by position."""
    names, seen = {}, {}
    for item in load_checklist():
        seen[item.section] = seen.get(item.section, 0) + 1
        names[f"{item.section.lower()}-{seen[item.section]:02d}"] = item.name
    return names


def test_every_shipped_checklist_item_resolves_to_a_value_in_a_rest_run(
    tmp_path, capsys
):
    rows = rest_rows(tmp_path, capsys)
    expected = shipped_item_names()
    assert sorted(row[0] for row in rows) == sorted(expected)
    assert {row[2] for row in rows} == {"gap"}


def test_every_core_item_maps_once_to_a_test_type_of_the_rest_profile():
    text = REST_PROFILE.read_text(encoding="utf-8")
    types = {row["Test type"] for row in table_rows(h2_section(text, "Test types"))}
    mapped = table_rows(h2_section(text, "Core checklist items"))
    core = [item.name for item in load_checklist() if item.section == "Core"]
    assert [row["Core item"] for row in mapped] == core
    assert {row["Test type"] for row in mapped} <= types | {NO_TEST}


def test_skipping_each_rest_test_type_marks_its_items_not_applicable(tmp_path, capsys):
    profile = checklist_coverage.profile_items(REST_PROFILE.read_text(encoding="utf-8"))
    names = shipped_item_names()
    for test_type, item_names in profile.items():
        rows = rest_rows(tmp_path, capsys, skipped=[test_type])
        skipped_rows = {
            row[0] for row in rows if row[2] == "not applicable (skipped by user)"
        }
        assert skipped_rows == {
            id for id, name in names.items() if name in item_names
        }, test_type
        assert skipped_rows, f"{test_type} maps no item"


# --- the report reference ----------------------------------------------------

REPORT_FILE = CONTRACT_TESTING_SCRIPTS_DIR.parent / "references" / "report-and-rerun.md"
SCRIPT_COLUMNS = ["ID", "Item", "Value", "Evidence"]
VALUES = ["covered (<test name>)", "not applicable (<reason>)", "gap"]


@pytest.fixture(scope="module")
def coverage_section() -> str:
    return h2_section(REPORT_FILE.read_text(encoding="utf-8"), "Checklist coverage")


def test_the_layout_places_checklist_coverage_after_the_coverage_section():
    layout = table_rows(h2_section(REPORT_FILE.read_text(encoding="utf-8"), "Layout"))
    sections = [row["Section"] for row in layout]
    assert sections.index("Checklist coverage") == sections.index("Coverage") + 1
    assert (
        "(#checklist-coverage)"
        in layout[sections.index("Checklist coverage")]["Content"]
    )


def test_the_reference_columns_match_the_columns_the_script_prints(
    coverage_section, tmp_path, capsys
):
    documented = [
        row["Column"] for row in table_rows(section(coverage_section, r"^### Columns$"))
    ]
    assert documented == SCRIPT_COLUMNS
    _, out, _ = run_script(
        tmp_path, capsys, protocol="asyncapi", roles=["consumer"], tests=[]
    )
    assert out.splitlines()[1] == "| " + " | ".join(SCRIPT_COLUMNS) + " |"


def test_the_reference_lists_the_three_values(coverage_section):
    rows = table_rows(section(coverage_section, r"^### Values$"))
    assert [row["Value"].strip("`") for row in rows] == VALUES


def test_the_not_applicable_reasons_the_script_prints_are_in_the_coverage_reason_list():
    reasons = {
        row["Reason"]
        for row in table_rows(
            h2_section(REPORT_FILE.read_text(encoding="utf-8"), "Coverage")
        )
    }
    assert {
        checklist_coverage.ROLE_NOT_SELECTED,
        checklist_coverage.SKIPPED_BY_USER,
    } <= reasons


@pytest.mark.parametrize(
    "tests",
    [
        {"test": "t", "items": []},
        [{"test": "t"}],
        [{"test": "t", "items": "Requests conform"}],
        [{"items": []}],
    ],
)
def test_a_tests_file_that_is_not_a_list_of_test_and_items_stops_the_script(
    tmp_path, capsys, tests
):
    code, out, err = run_script(
        tmp_path, capsys, protocol="asyncapi", roles=["consumer"], tests=tests
    )
    assert (code, out) == (1, "")
    assert "tests file" in err
