"""The lint-failure stop of the contract-testing skill: what a run prints when the
spec breaks a REST lint rule (`references/report-and-rerun.md`, the section
"Lint-failure stop").

Provenance. The transcript under `fixtures/contract_testing/lint-stop/` is not a
recording of a live model run. It was written from the procedure in
report-and-rerun.md, with the counts and locations taken from the reference
evaluator over `rest-lint/many-violations.json`. It is a snapshot that shows the
checkers below stay stable; it cannot show that they are right. A change to the
transcript is a new transcript, never a fix to make a test pass.

Correctness is pinned two ways. The checkers derive the expected groups from the
evaluator and the expected hints from the tables of lint-rules.md. The oracle
section holds the counts, the locations and the hints of the same spec as
literals, counted by hand from the fixture, and calls no evaluator or checker
for its expected values. The seeded-bad copies of the transcript show that each
rule can fail.

No test starts a tool or a container."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

import pytest
from contract_testing_lint_evaluator import evaluate
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    all_fenced_blocks,
    h2_section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from contract_report import RESULT_PREFIX

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
REPORT_TEXT = (SKILL_DIR / "references" / "report-and-rerun.md").read_text(
    encoding="utf-8"
)
LINT_TEXT = (SKILL_DIR / "references" / "rest" / "lint-rules.md").read_text(
    encoding="utf-8"
)
FIXTURES = Path(__file__).parent / "fixtures" / "contract_testing"
SPEC = FIXTURES / "rest-lint" / "many-violations.json"
TRANSCRIPT = FIXTURES / "lint-stop" / "many-violations.txt"

HEADER = re.compile(r"\[spec lint\] (\d+) findings in (\d+) rules")
GROUP = re.compile(r"([a-z0-9-]+) \((\d+)\)")
LOCATION = re.compile(r"  (#/\S*)")
FIX = re.compile(r"  Fix: (.+)")
WROTE_NO_TEST = re.compile(r"The skill wrote no test\. The spec breaks (\d+) rules\.")
NEXT = re.compile(r'Next: /contract-testing "([^"]*)" --component "([^"]*)"')
INVOCATION = re.compile(r'\$ /contract-testing "([^"]*)" --component "([^"]*)".*')
GENERATION_STEP = re.compile(r"\[[567][ \]]")
STATUS_ROW = re.compile(r"\s*\|")
PORCELAIN = "  git status --porcelain:"
STOP_RESULT = f"{RESULT_PREFIX}blocked"


# --- what the sources say -------------------------------------------------


def documented_rules() -> list[str]:
    """The rule names of the Rules table of lint-rules.md, in table order."""
    return [
        row["Rule"].strip("`") for row in table_rows(h2_section(LINT_TEXT, "Rules"))
    ]


def documented_hints() -> dict[str, list[str]]:
    """The fix hints of each rule, in the order a group prints them: the hint of
    the Rules table, then the hint of the strict-request exception table."""
    hints = {
        row["Rule"].strip("`"): [row["Fix hint"].strip("`")]
        for row in table_rows(h2_section(LINT_TEXT, "Rules"))
    }
    (without_reason,) = [
        row["Fix hint"].strip("`")
        for row in table_rows(h2_section(LINT_TEXT, "Strict-request exception"))
        if row["Schema state"].startswith("Closed, exception without a usable reason")
    ]
    hints["request-schemas-stay-open"].append(without_reason)
    return hints


def hint_cell(rule: str, hint: str) -> str:
    """The documented hint that `hint` is a form of. A cell may hold `<name>`
    for a field name, so it is matched as a pattern."""
    for cell in documented_hints()[rule]:
        pattern = r"\S+".join(re.escape(part) for part in cell.split("<name>"))
        if re.fullmatch(pattern, hint):
            return cell
    raise AssertionError(f"{rule}: no documented hint matches {hint!r}")


class Group(NamedTuple):
    rule: str
    count: int
    locations: list[str]
    hints: list[str]


def expected_groups(doc: dict) -> list[Group]:
    """One group for each rule with a finding, as the procedure prints it. Read
    from the evaluator and the documented tables, never from a transcript."""
    cells = documented_hints()
    groups = []
    for rule, found in evaluate(doc).items():
        if not found:
            continue
        used = {hint_cell(rule, f.hint) for f in found}
        groups.append(
            Group(
                rule,
                len(found),
                sorted(f.location for f in found),
                [cell for cell in cells[rule] if cell in used],
            )
        )
    return groups


# --- what a stop prints ------------------------------------------------------


def parse_groups(text: str) -> list[Group]:
    groups: list[Group] = []
    for line in text.splitlines():
        if match := GROUP.fullmatch(line):
            groups.append(Group(match[1], int(match[2]), [], []))
        elif groups and (match := LOCATION.fullmatch(line)):
            groups[-1].locations.append(match[1])
        elif groups and (match := FIX.fullmatch(line)):
            groups[-1].hints.append(match[1])
    return groups


def line_matching(text: str, pattern: re.Pattern[str]) -> re.Match[str] | None:
    return next(
        (m for line in text.splitlines() if (m := pattern.fullmatch(line))), None
    )


def stop_problems(text: str) -> list[str]:
    """Why `text` is not a lint-failure stop. Empty when the output has the
    header with the right totals, one group for each failing rule in the
    documented order, a count and a sorted location list that agree, only
    documented hints, each printed once, the no-test line, the rerun command,
    no step of the generation, and the `blocked` result line last."""
    problems = []
    groups = parse_groups(text)
    header = line_matching(text, HEADER)
    if header is None:
        problems.append("no [spec lint] header")
    elif (int(header[1]), int(header[2])) != (
        sum(g.count for g in groups),
        len(groups),
    ):
        problems.append(f"header says {header[1]} findings in {header[2]} rules")
    order = documented_rules()
    names = [g.rule for g in groups]
    ranks = [order.index(name) for name in names if name in order]
    if len(ranks) != len(names) or ranks != sorted(set(ranks)):
        problems.append(f"groups are {names}, not once each in the order {order}")
    cells = documented_hints()
    for g in groups:
        if g.count != len(g.locations):
            problems.append(f"{g.rule} says {g.count} but lists {len(g.locations)}")
        if g.locations != sorted(g.locations):
            problems.append(f"{g.rule} locations are not sorted")
        allowed = cells.get(g.rule, [])
        if not g.hints or not set(g.hints) <= set(allowed):
            problems.append(f"{g.rule} hints are {g.hints}, not from {allowed}")
        if g.hints != [c for c in allowed if c in g.hints]:
            problems.append(f"{g.rule} hints are out of order or repeated")
    printed = [h for g in groups for h in g.hints]
    repeated = sorted({h for h in printed if printed.count(h) > 1})
    if repeated:
        problems.append(f"hints printed more than once: {repeated}")
    problems += tail_problems(text, len(groups))
    return problems


def tail_problems(text: str, rule_count: int) -> list[str]:
    lines = text.splitlines()
    problems = []
    wrote = line_matching(text, WROTE_NO_TEST)
    if wrote is None or int(wrote[1]) != rule_count:
        problems.append("no 'wrote no test' line for the groups printed")
    if line_matching(text, NEXT) is None:
        problems.append("no rerun command")
    if [ln for ln in lines if ln.startswith(RESULT_PREFIX)] != [STOP_RESULT]:
        problems.append("not exactly one blocked result line")
    if lines[-1] != STOP_RESULT:
        problems.append("the result line is not last")
    generated = [
        ln for ln in lines if GENERATION_STEP.match(ln) or STATUS_ROW.match(ln)
    ]
    if generated:
        problems.append(f"the run went on to generate: {generated}")
    return problems


def run_problems(text: str, doc: dict) -> list[str]:
    """`stop_problems`, plus what only a run shows: the groups are the ones the
    evaluator finds in `doc`, the rerun command repeats the invocation, and the
    tree is clean."""
    problems = stop_problems(text)
    if parse_groups(text) != expected_groups(doc):
        problems.append(
            f"groups are {parse_groups(text)}, expected {expected_groups(doc)}"
        )
    invoked, rerun = line_matching(text, INVOCATION), line_matching(text, NEXT)
    if invoked is None or rerun is None or invoked.groups() != rerun.groups():
        problems.append("the rerun command is not the invocation")
    status = [ln for ln in text.splitlines() if ln.startswith(PORCELAIN)]
    if status != [f"{PORCELAIN} (clean)"]:
        problems.append(f"tree is not clean: {status}")
    return problems


# --- the recorded transcript ------------------------------------------------


def good() -> str:
    return TRANSCRIPT.read_text(encoding="utf-8")


def spec() -> dict:
    return json.loads(SPEC.read_text(encoding="utf-8"))


def test_the_transcript_is_the_stop_for_the_findings_the_evaluator_reports():
    assert run_problems(good(), spec()) == []


def test_the_transcript_names_no_host_path():
    assert not re.search(r"/Users/|/private/|/var/folders/", good())


def test_the_stop_example_in_the_report_reference_passes_the_same_shape_rules():
    (example,) = [b for b in all_fenced_blocks(REPORT_TEXT) if "[spec lint]" in b]
    assert stop_problems(example) == []


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / "rest-lint" / name).read_text(encoding="utf-8"))


def test_a_spec_that_breaks_one_rule_once_prints_one_group_of_one():
    groups = expected_groups(load_fixture("operations-list-error-responses.json"))
    assert [(g.rule, g.count) for g in groups] == [
        ("operations-list-error-responses", 1)
    ]


def test_a_compliant_spec_has_no_group_so_the_run_does_not_stop():
    assert expected_groups(load_fixture("compliant.json")) == []


# --- independent oracles: literals counted by hand ---------------------------
#
# Each value is counted from rest-lint/many-violations.json and the tables of
# lint-rules.md. None comes from `evaluate`, `expected_groups` or a transcript.

ORACLE_COUNTS = {
    # Order, Order.shipping and Customer are open response objects.
    "response-schemas-closed": 3,
    # Order.shipping and NewCustomer list properties and no required list.
    "required-fields-listed": 2,
    # Order.note, NewOrder.coupon, Customer.email and Customer.phone.
    "optional-fields-state-nullable": 4,
    # GET /orders/{id} lists only a 500, and GET /customers/{id} only a 200.
    "operations-list-error-responses": 2,
    # Both POST request bodies, and the 201 response body of POST /orders.
    "operation-bodies-have-examples": 3,
    # NewOrder is closed with no exception; NewCustomer's exception is blank.
    "request-schemas-stay-open": 2,
}
ORACLE_TOTAL = 16
ORACLE_ORDER_ERRORS = [
    "#/paths/~1customers~1{id}/get/responses",
    "#/paths/~1orders~1{id}/get/responses",
]
ORACLE_STAY_OPEN_HINTS = [
    "remove additionalProperties: false from this schema.",
    "add a non-empty reason string to x-contract-testing-reject-unknown-fields.",
]


def test_the_evaluator_counts_the_findings_of_each_rule_as_counted_by_hand():
    counts = {rule: len(found) for rule, found in evaluate(spec()).items()}
    assert counts == ORACLE_COUNTS
    assert sum(counts.values()) == ORACLE_TOTAL


def test_the_transcript_groups_the_findings_as_counted_by_hand():
    groups = parse_groups(good())
    assert {g.rule: g.count for g in groups} == ORACLE_COUNTS
    assert f"[spec lint] {ORACLE_TOTAL} findings in 6 rules" in good().splitlines()
    assert [g.rule for g in groups] == [
        "response-schemas-closed",
        "required-fields-listed",
        "optional-fields-state-nullable",
        "operations-list-error-responses",
        "operation-bodies-have-examples",
        "request-schemas-stay-open",
    ]


def test_a_group_lists_the_locations_of_its_findings_by_hand():
    by_rule = {g.rule: g for g in parse_groups(good())}
    assert by_rule["operations-list-error-responses"].locations == ORACLE_ORDER_ERRORS


def test_each_fix_hint_is_printed_once_and_a_rule_with_two_kinds_prints_both():
    by_rule = {g.rule: g for g in parse_groups(good())}
    assert by_rule["request-schemas-stay-open"].hints == ORACLE_STAY_OPEN_HINTS
    assert len(re.findall(r"^  Fix: ", good(), re.MULTILINE)) == 7
    assert good().count("Fix: add nullable: true or nullable: false to <name>.") == 1


def test_the_stop_ends_before_generation_with_the_rerun_command_and_a_clean_tree():
    lines = good().splitlines()
    assert lines[-4:] == [
        "The skill wrote no test. The spec breaks 6 rules.",
        'Next: /contract-testing "<tmp>" --component "orders"',
        "  git status --porcelain: (clean)",
        "contract-testing-result: blocked",
    ]
    assert not [ln for ln in lines if ln.startswith(("[5", "[6", "[7"))]


# --- seeded-bad copies: each rule must be able to fail ----------------------


def lines_of(text: str) -> list[str]:
    return text.splitlines()


def joined(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"


def without_line(prefix: str):
    def edit(text: str) -> str:
        lines = lines_of(text)
        lines.remove(next(ln for ln in lines if ln.startswith(prefix)))
        return joined(lines)

    return edit


def replacing(old: str, new: str):
    def edit(text: str) -> str:
        assert old in text
        return text.replace(old, new, 1)

    return edit


def group_span(lines: list[str], rule: str) -> slice:
    """The lines of the group of `rule`: its header and the indented lines."""
    start = next(i for i, ln in enumerate(lines) if ln.startswith(f"{rule} ("))
    end = start + 1
    while lines[end].startswith("  "):
        end += 1
    return slice(start, end)


def without_group(rule: str):
    def edit(text: str) -> str:
        lines = lines_of(text)
        del lines[group_span(lines, rule)]
        return joined(lines)

    return edit


def group_moved_first(rule: str):
    def edit(text: str) -> str:
        lines = lines_of(text)
        block = lines[group_span(lines, rule)]
        del lines[group_span(lines, rule)]
        first = next(i for i, ln in enumerate(lines) if GROUP.fullmatch(ln))
        lines[first:first] = block
        return joined(lines)

    return edit


def appended_before_result(*extra: str):
    def edit(text: str) -> str:
        lines = lines_of(text)
        return joined([*lines[:-1], *extra, lines[-1]])

    return edit


GENERATED_TEST = "src/test/java/example/orders/OrderContractTest.java"

# The checks that read a transcript against the spec only a run shows.
RUN_BAD = {
    "a group left out": (
        without_group("operations-list-error-responses"),
        "groups are",
    ),
    "a wrong count in a group": (
        replacing("response-schemas-closed (3)", "response-schemas-closed (2)"),
        "groups are",
    ),
    "a location left out": (
        without_line("  #/components/schemas/Order/properties/note"),
        "groups are",
    ),
    "a rerun command for another component": (
        replacing(
            'Next: /contract-testing "<tmp>" --component "orders"',
            'Next: /contract-testing "<tmp>" --component "billing"',
        ),
        "rerun command is not the invocation",
    ),
    "a generated test file left in the tree": (
        replacing(
            "git status --porcelain: (clean)",
            f"git status --porcelain: ?? {GENERATED_TEST}",
        ),
        "tree is not clean",
    ),
}
# The checks that read a transcript alone.
SHAPE_BAD = {
    "a fix hint left out": (
        without_line("  Fix: add an examples entry"),
        "operation-bodies-have-examples hints are []",
    ),
    "a fix hint printed twice": (
        replacing(
            "  Fix: add a 4xx or default response with a body schema.\n",
            "  Fix: add a 4xx or default response with a body schema.\n"
            "  Fix: add a 4xx or default response with a body schema.\n",
        ),
        "printed more than once",
    ),
    "a fix hint that the rules table does not hold": (
        replacing(
            "Fix: add a required list that names each field that is always present.",
            "Fix: fix the schema.",
        ),
        "required-fields-listed hints are",
    ),
    "a header total that is not the sum of the groups": (
        replacing("[spec lint] 16 findings", "[spec lint] 15 findings"),
        "header says",
    ),
    "groups out of the documented order": (
        group_moved_first("request-schemas-stay-open"),
        "not once each in the order",
    ),
    "a count that is not the number of locations": (
        replacing(
            "optional-fields-state-nullable (4)", "optional-fields-state-nullable (5)"
        ),
        "says 5 but lists 4",
    ),
    "the generation step after the lint": (
        appended_before_result("[5 write] wrote " + GENERATED_TEST),
        "the run went on to generate",
    ),
    "a status table after the lint": (
        appended_before_result("| File | Status |"),
        "the run went on to generate",
    ),
    "the rerun command left out": (
        without_line("Next: "),
        "no rerun command",
    ),
    "a result line other than blocked": (
        replacing(
            "contract-testing-result: blocked", "contract-testing-result: passed"
        ),
        "not exactly one blocked result line",
    ),
}


@pytest.mark.parametrize("name", RUN_BAD)
def test_a_run_that_departs_from_the_spec_fails_the_run_check(name):
    edit, expected = RUN_BAD[name]
    problems = run_problems(edit(good()), spec())
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize("name", SHAPE_BAD)
def test_a_stop_that_departs_from_the_procedure_fails_the_shape_check(name):
    edit, expected = SHAPE_BAD[name]
    problems = stop_problems(edit(good()))
    assert any(expected in p for p in problems), problems
