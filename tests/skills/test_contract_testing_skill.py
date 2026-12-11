"""Structure of contract-testing/SKILL.md: frontmatter, arguments, gate order,
glossary, stop table, size, and reference links. Every check reads a parsed
structure through skill_doc_helpers."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    frontmatter_fields,
    h2_section,
    parse_arguments_section,
    table_rows,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
MAX_SKILL_LINES = 150

EXPECTED_ARGUMENTS = {
    "<target>",
    "--component",
    "--stack",
    "--yes",
    "--unattended",
    "--choose-tools",
    "--provider-spec",
    "--spec-version",
    "--include-writes",
}
RETIRED_FLAG = "--approved"
AUDIT_LOG = ".claude/metrics/config-changelog.jsonl"
AUDIT_GATES = ["roles", "artifact or draft approval", "other-tool"]
# Gate order named by the plan: later gates must hold a higher step number.
GATE_ORDER = ["component", "preflight", "roles", "artifact approval", "write"]
ALL_RESULTS = {"passed", "draft-only", "blocked", "not-run", "failed"}
# Each stop condition and the result it ends the run with.
EXPECTED_STOPS = {
    "missing-tool": "not-run",
    "pin-unreadable": "not-run",
    "unparseable-artifact": "not-run",
    "drafts-unapproved": "draft-only",
    "draft-declined": "draft-only",
    "other-tool-unattended": "blocked",
    "other-tool-declined": "blocked",
    "roles-rejected": "blocked",
    "roles-unapproved": "blocked",
    "component-ambiguous": "blocked",
    "component-unknown": "blocked",
    "target-unknown": "blocked",
}
EXPECTED_TERMS = {
    "consumer",
    "provider",
    "contract artifact",
    "examples artifact",
    "draft",
    "target",
    "unattended",
    "verified",
    "vacuous",
    "contract-violation",
    "setup-error",
    "not-run",
    "tree-changed",
}
RUN_MODE_LABELS = {"Unattended", "Interactive"}
LOOPBACK_PREFIX = "127.0.0.1:"

STEP_HEADING_PATTERN = re.compile(r"^### (\d+)\. (.+)$", re.MULTILINE)
ARGUMENT_BULLET_PATTERN = re.compile(r"^- (?:Positional: )?`([^`\s]+)", re.MULTILINE)
RESULT_LINE_PATTERN = re.compile(r"^`contract-testing-result: ([^`]+)`$")
CONDITION_REF_PATTERN = re.compile(r"`([a-z]+(?:-[a-z]+)+)` condition")
DOCKER_RUN_PATTERN = re.compile(r"\bdocker\s+run\b(.*)$")
PUBLISH_FLAG_PATTERN = re.compile(r"(?<![\w-])(?:-p|--publish)(?:\s+|=)(\S+)")
PUBLISH_ALL_PATTERN = re.compile(r"(?<![\w-])(?:-P|--publish-all)(?![\w-])")
CODE_SPAN_PATTERN = re.compile(r"`([^`]+)`")
ASSESSMENT_INPUT_PATTERN = re.compile(r"cd-test-architecture|assessment", re.IGNORECASE)
# A step that writes: any form of "write" anywhere in the step, apart from a
# negation ("not written", "write no file") or a reference to the Write step.
FILE_WRITE_PATTERN = re.compile(
    r"(?<!not )(?<!never )\b(?:writes?|writing|wrote|written)\b(?! no\b)(?! step\b)",
    re.IGNORECASE,
)
REPORT_ARGUMENT_PATTERN = re.compile(r"--report\b|\breport <", re.IGNORECASE)
STANDALONE_SECTIONS = (
    "Parse Arguments",
    "Steps",
    "Stop conditions",
    "Flag rules",
    "Constraints",
)
STEP_BODY_PATTERN = r"^### {number}\. .+?$(.*?)(?=^### |\Z)"
PRINTED_COMMAND_PATTERN = re.compile(r"`(/contract-testing [^`]*)`")
URL_PATTERN = re.compile(r"https?://", re.IGNORECASE)
MODE_LABEL_PATTERN = re.compile(r"(Unattended) or `--yes`:|(Interactive):")


@pytest.fixture(scope="module")
def text() -> str:
    return SKILL_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def stop_rows(text) -> list[dict[str, str]]:
    return table_rows(h2_section(text, "Stop conditions"))


def step_numbers(text: str) -> dict[str, int]:
    """Step number by lower-cased step title."""
    steps = h2_section(text, "Steps")
    return {
        title.strip().lower(): int(n)
        for n, title in STEP_HEADING_PATTERN.findall(steps)
    }


def condition_refs(text: str) -> list[str]:
    """Ids named as "the `<id>` condition", in text order."""
    return CONDITION_REF_PATTERN.findall(text)


def publish_violations(text: str) -> list[str]:
    """Each port publish on a `docker run` line that is not bound to loopback,
    and each publish-all flag. A trailing backslash joins the next line."""
    joined = text.replace("\\\n", " ")
    found = []
    for line in joined.splitlines():
        run = DOCKER_RUN_PATTERN.search(line)
        if run is None:
            continue
        args = run.group(1)
        found += [
            value
            for value in PUBLISH_FLAG_PATTERN.findall(args)
            if not value.startswith(LOOPBACK_PREFIX)
        ]
        found += PUBLISH_ALL_PATTERN.findall(args)
    return found


def step_body(text: str, number: int) -> str:
    """The text of the numbered step, up to the next step heading."""
    steps = h2_section(text, "Steps")
    match = re.search(
        STEP_BODY_PATTERN.format(number=number), steps, re.MULTILINE | re.DOTALL
    )
    return match.group(1) if match else ""


def unquoted_placeholder_commands(cells: list[str], placeholder: str) -> list[str]:
    """Printed `/contract-testing` commands that name `placeholder` unquoted."""
    commands = [c for cell in cells for c in PRINTED_COMMAND_PATTERN.findall(cell)]
    return [c for c in commands if placeholder in c and f'"{placeholder}"' not in c]


def result_of(cell: str) -> str | None:
    match = RESULT_LINE_PATTERN.match(cell.strip())
    return match.group(1).strip() if match else None


def test_constraints_publish_microcks_ports_on_loopback_only(text):
    constraints = h2_section(text, "Constraints")
    commands = [
        span
        for span in CODE_SPAN_PATTERN.findall(constraints)
        if DOCKER_RUN_PATTERN.search(span)
    ]
    assert [PUBLISH_FLAG_PATTERN.findall(c) for c in commands] == [
        [f"{LOOPBACK_PREFIX}<host>:<container>"]
    ]


def test_no_docker_run_example_in_the_skill_directory_exposes_a_port():
    offenders = {
        path.name: publish_violations(path.read_text(encoding="utf-8"))
        for path in sorted(SKILL_DIR.rglob("*.md"))
    }
    assert {name: found for name, found in offenders.items() if found} == {}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("docker run -p 127.0.0.1:8080:8080 img", []),
        ("docker run -p 8080:8080 img", ["8080:8080"]),
        ("docker run -p 0.0.0.0:8080:8080 img", ["0.0.0.0:8080:8080"]),
        ("docker run --publish=9090:9090 img", ["9090:9090"]),
        ("docker run -p 127.0.0.1:1:1 -p 2:2 img", ["2:2"]),
        ("docker run -P img", ["-P"]),
        ("docker run --publish-all img", ["--publish-all"]),
        ("docker run \\\n  -p 3:3 \\\n  img", ["3:3"]),
        ("docker run --rm img", []),
        ("curl -p 8080:8080 host", []),
    ],
)
def test_publish_scan_flags_every_port_not_bound_to_loopback(text, expected):
    assert publish_violations(text) == expected


def test_target_must_be_an_existing_directory_or_stop_as_unknown(text, stop_rows):
    assert "target-unknown" in condition_refs(step_body(text, 1))
    unknown = next(r for r in stop_rows if r["Id"] == "`target-unknown`")
    assert result_of(unknown["Result line"]) == "blocked"


def test_component_must_match_a_detected_component_or_stop_as_unknown(text, stop_rows):
    gate = step_body(text, 1)
    assert "component-unknown" in condition_refs(gate)
    unknown = next(r for r in stop_rows if r["Id"] == "`component-unknown`")
    assert result_of(unknown["Result line"]) == "blocked"


@pytest.mark.parametrize("placeholder", ["<component>", "<target>"])
def test_every_printed_command_quotes_the_target_and_the_component(
    stop_rows, placeholder
):
    cells = [row["Next command"] for row in stop_rows]
    assert [c for c in cells if placeholder in c] != []
    assert unquoted_placeholder_commands(cells, placeholder) == []


def test_every_component_command_passes_the_component_as_a_flag(stop_rows):
    commands = [
        c
        for row in stop_rows
        for c in PRINTED_COMMAND_PATTERN.findall(row["Next command"])
        if "<component>" in c
    ]
    assert [c for c in commands if '--component "<component>"' not in c] == []


def unattended_without_yes(commands: list[str]) -> list[str]:
    """Printed commands that pass `--unattended` and not `--yes`. An unattended
    run without `--yes` always stops at `roles-unapproved`."""
    return [c for c in commands if "--unattended" in c and "--yes" not in c]


def test_no_next_command_runs_unattended_without_yes(stop_rows):
    commands = [
        c
        for row in stop_rows
        for c in PRINTED_COMMAND_PATTERN.findall(row["Next command"])
    ]
    assert unattended_without_yes(commands) == []


def test_unattended_scan_flags_a_command_without_yes():
    assert unattended_without_yes(
        ["/contract-testing --unattended", "/contract-testing --unattended --yes"]
    ) == ["/contract-testing --unattended"]


@pytest.mark.parametrize(
    ("cell", "placeholder", "expected"),
    [
        ('`/contract-testing --component "<component>"`', "<component>", []),
        (
            "`/contract-testing --component <component> --yes`",
            "<component>",
            ["/contract-testing --component <component> --yes"],
        ),
        ('`/contract-testing "<target>"`', "<target>", []),
        (
            "`/contract-testing <target> --unattended`",
            "<target>",
            ["/contract-testing <target> --unattended"],
        ),
        ('`/contract-testing "<target>"`', "<component>", []),
        ("`/other <component>`", "<component>", []),
        ("Run the install command.", "<target>", []),
    ],
)
def test_quote_scan_flags_an_unquoted_placeholder(cell, placeholder, expected):
    assert unquoted_placeholder_commands([cell], placeholder) == expected


def test_verify_step_never_targets_the_servers_section_of_an_artifact(text):
    verify = step_body(text, 6)
    spans = CODE_SPAN_PATTERN.findall(verify)
    assert "servers" in spans
    assert URL_PATTERN.search(verify) is None


# contract-pin: anchor: write-boundary link and the repo-root rule
def test_write_step_links_the_boundary_and_keeps_writes_inside_the_repo(text):
    write = step_body(text, 5)
    assert "report-and-rerun.md#write-boundary" in write
    assert "target repo root" in write


# contract-pin: frontmatter: name and user-invocable
def test_frontmatter_declares_a_user_invocable_contract_testing_skill(text):
    fields = frontmatter_fields(text)
    assert fields["name"] == "contract-testing"
    assert fields["user-invocable"] == "true"


def test_retired_approved_flag_appears_nowhere_in_the_skill_directory():
    holders = [
        path.name
        for path in sorted(SKILL_DIR.rglob("*.md"))
        if RETIRED_FLAG in path.read_text(encoding="utf-8")
    ]
    assert holders == []


# contract-pin: command: the env var that makes a run unattended
def test_unattended_covers_the_auto_approve_env_var(text):
    unattended = next(
        row["Meaning"]
        for row in table_rows(h2_section(text, "Glossary"))
        if row["Term"] == "unattended"
    )
    assert "DEV_TEAM_AUTO_APPROVE=1" in unattended


# contract-pin: path: audit log path and protocol link
def test_audit_trail_names_the_log_the_protocol_and_each_gate(text):
    audit = h2_section(text, "Audit trail")
    assert AUDIT_LOG in audit
    assert "human-oversight-protocol" in audit
    assert "`--yes`" in audit
    assert [gate for gate in AUDIT_GATES if gate not in audit] == []


# contract-pin: path: audit log path shared with the protocol
def test_audit_trail_log_is_the_one_the_protocol_defines():
    protocol = PLUGIN_ROOT / "skills" / "human-oversight-protocol" / "SKILL.md"
    assert AUDIT_LOG in protocol.read_text(encoding="utf-8")


def test_parse_arguments_holds_each_documented_argument(text):
    found = set(ARGUMENT_BULLET_PATTERN.findall(parse_arguments_section(text)))
    assert found == EXPECTED_ARGUMENTS


def test_gates_run_in_the_planned_order(text):
    numbers = step_numbers(text)
    assert [gate for gate in GATE_ORDER if gate not in numbers] == []
    in_order = [numbers[gate] for gate in GATE_ORDER]
    assert in_order == sorted(set(in_order))


def standalone_problems(text: str) -> list[str]:
    """Lines of the procedure that take an assessment report as input, and a
    missing preflight step. The procedure is the arguments, the steps, the
    stop table, the flag rules, and the constraints; the opening line may say
    no report is needed."""
    problems = []
    if "preflight" not in step_numbers(text):
        problems.append("no preflight step")
    for name in STANDALONE_SECTIONS:
        problems += [
            f"{name}: {line.strip()}"
            for line in h2_section(text, name).splitlines()
            if ASSESSMENT_INPUT_PATTERN.search(line)
            or REPORT_ARGUMENT_PATTERN.search(line)
        ]
    return problems


def test_skill_runs_standalone_with_no_assessment_report(text):
    assert standalone_problems(text) == []


def test_standalone_check_fails_when_preflight_reads_an_assessment_report(text):
    mutated = text.replace(
        "### 2. Preflight\n\n",
        "### 2. Preflight\n\n0. Read the `/cd-test-architecture` report.\n",
    )
    assert mutated != text
    assert standalone_problems(mutated) == [
        "Steps: 0. Read the `/cd-test-architecture` report."
    ]


def test_standalone_check_fails_when_an_argument_takes_a_report(text):
    mutated = text.replace(
        "- `--yes`", "- `--report <path>` — the assessment to start from.\n- `--yes`", 1
    )
    assert mutated != text
    assert standalone_problems(mutated) == [
        "Parse Arguments: - `--report <path>` — the assessment to start from."
    ]


def test_standalone_check_fails_when_an_argument_takes_a_report_without_naming_an_assessment(
    text,
):
    mutated = text.replace(
        "- `--yes`", "- `--report <path>` — start from it.\n- `--yes`", 1
    )
    assert mutated != text
    assert standalone_problems(mutated) == [
        "Parse Arguments: - `--report <path>` — start from it."
    ]


@pytest.mark.parametrize("name", ["Flag rules", "Constraints"])
def test_standalone_check_covers_the_flag_rules_and_the_constraints(text, name):
    heading = f"## {name}\n"
    mutated = text.replace(heading, f"{heading}\n- Read the assessment first.\n", 1)
    assert mutated != text
    assert standalone_problems(mutated) == [f"{name}: - Read the assessment first."]


def roles_gate_problems(text: str) -> list[str]:
    """What breaks the rule that roles are reported and confirmed before any
    write: the roles step must report, then hold writes until confirmed; no
    earlier step may write; and the write step must come after."""
    numbers = step_numbers(text)
    if "roles" not in numbers or "write" not in numbers:
        return ["roles or write step is missing"]
    roles = numbers["roles"]
    problems = []
    body = step_body(text, roles)
    report = re.search(r"^\d+\. Report the roles", body, re.MULTILINE)
    hold = re.search(
        r"^\d+\. Write no file until the user confirms", body, re.MULTILINE
    )
    if report is None:
        problems.append("roles step does not report the roles")
    if hold is None:
        problems.append("roles step does not hold writes until confirmation")
    if report and hold and report.start() > hold.start():
        problems.append("roles step holds writes before it reports the roles")
    problems += [
        f"step {n} writes before the roles are confirmed"
        for n in range(1, roles)
        if FILE_WRITE_PATTERN.search(step_body(text, n))
    ]
    if numbers["write"] < roles:
        problems.append("write step comes before the roles step")
    return problems


def test_roles_are_reported_and_confirmed_before_any_write(text):
    assert roles_gate_problems(text) == []


@pytest.mark.parametrize(
    ("line", "writes"),
    [
        ("4. Write the contract tests now.", True),
        ("4. Files were written here.", True),
        ("4. The tests wrote a file.", True),
        ("4. Install nothing and write a lockfile.", True),
        ("4. This step writes the config.", True),
        ("4. Writing the stub comes first.", True),
        ("4. Write no file until the user confirms.", False),
        ("4. The tests are not written yet.", False),
        ("4. Tests are never written here.", False),
        ("4. The text mentions the Write step.", False),
    ],
)
def test_write_pattern_reads_any_unnegated_write(line, writes):
    assert bool(FILE_WRITE_PATTERN.search(line)) is writes


def test_roles_check_fails_when_an_earlier_step_writes(text):
    mutated = text.replace("4. Install nothing.", "4. Write the contract tests now.", 1)
    assert mutated != text
    assert roles_gate_problems(mutated) == [
        "step 2 writes before the roles are confirmed"
    ]


def test_roles_check_fails_when_the_confirmation_hold_is_removed(text):
    mutated = re.sub(
        r"^3\. Write no file until.*$", "3. Continue.", text, flags=re.MULTILINE
    )
    assert mutated != text
    assert roles_gate_problems(mutated) == [
        "roles step does not hold writes until confirmation"
    ]


def test_roles_check_fails_when_the_write_step_precedes_the_roles_step(text):
    mutated = text.replace("### 3. Roles", "### 9. Roles").replace(
        "### 5. Write", "### 4. Write"
    )
    assert mutated != text
    assert "write step comes before the roles step" in roles_gate_problems(mutated)


def test_glossary_defines_each_term(text):
    rows = table_rows(h2_section(text, "Glossary"))
    assert {row["Term"] for row in rows} == EXPECTED_TERMS
    assert [row["Term"] for row in rows if not row["Meaning"]] == []


def test_stop_table_holds_exactly_the_planned_conditions(stop_rows):
    assert sorted(row["Id"].strip("`") for row in stop_rows) == sorted(EXPECTED_STOPS)


def test_each_stop_condition_ends_with_its_planned_result(stop_rows):
    found = {row["Id"].strip("`"): result_of(row["Result line"]) for row in stop_rows}
    assert found == EXPECTED_STOPS
    assert set(found.values()) <= ALL_RESULTS


def test_stop_table_rows_name_a_message_and_a_next_command(stop_rows):
    empty = [
        row["Id"] for row in stop_rows if not row["Message"] or not row["Next command"]
    ]
    assert empty == []


def test_missing_tool_row_covers_unattended_and_interactive_runs(stop_rows):
    message = next(r for r in stop_rows if r["Id"] == "`missing-tool`")["Message"]
    labels = {a or b for a, b in MODE_LABEL_PATTERN.findall(message)}
    assert labels == RUN_MODE_LABELS


def test_every_condition_reference_names_a_row_and_every_row_is_referenced(
    text, stop_rows
):
    ids = {row["Id"].strip("`") for row in stop_rows}
    refs = {
        ref
        for path in [SKILL_FILE, *sorted((SKILL_DIR / "references").glob("*.md"))]
        for ref in condition_refs(path.read_text(encoding="utf-8"))
    }
    assert refs - ids == set()
    assert ids - refs == set()


def test_final_line_names_every_result_value_as_a_schema_field(text):
    final = h2_section(text, "Final line")
    union = re.search(r"contract-testing-result: <([^>]+)>", final)
    assert union is not None
    assert set(union.group(1).split("|")) == ALL_RESULTS


def test_skill_stays_within_the_line_budget(text):
    assert len(text.splitlines()) <= MAX_SKILL_LINES


def test_every_reference_file_is_linked_from_the_skill(text):
    refs = sorted((SKILL_DIR / "references").glob("*.md"))
    assert refs
    unlinked = [ref.name for ref in refs if f"references/{ref.name}" not in text]
    assert unlinked == []


STEPS_SAMPLE = (
    "## Steps\n\n### 1. Component\n\ntext\n\n### 2. Pre Flight\n\n#### 3. no\n"
)


def test_step_numbers_reads_numbered_h3_titles_only():
    assert step_numbers(STEPS_SAMPLE) == {"component": 1, "pre flight": 2}


def test_step_numbers_ignores_a_heading_outside_the_steps_section():
    assert step_numbers("## Other\n\n### 1. Component\n\n## Steps\n\nnone\n") == {}


def test_argument_extractor_reads_flag_and_positional_bullets_only():
    section = (
        "- Positional: `<target>`. Ask.\n"
        "- `--component <name>` — one component.\n"
        "- `--unattended` — never ask.\n"
        "- plain bullet with `--ignored`\n"
        "  - `--nested` indented bullet\n"
    )
    found = ARGUMENT_BULLET_PATTERN.findall(section)
    assert found == ["<target>", "--component", "--unattended"]


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("`contract-testing-result: blocked`", "blocked"),
        ("`contract-testing-result: not-run`", "not-run"),
        ("contract-testing-result: blocked", None),
        ("`result: blocked`", None),
        ("", None),
    ],
)
def test_result_extractor_reads_a_backticked_result_line_only(cell, expected):
    assert result_of(cell) == expected


def test_condition_extractor_reads_hyphenated_ids_followed_by_condition():
    sample = (
        "Follow the `missing-tool` condition. Then `blocked` and `a-b` row. "
        "See the `draft-declined` condition in Stop conditions."
    )
    assert condition_refs(sample) == ["missing-tool", "draft-declined"]


def test_mode_label_extractor_reads_both_run_modes():
    message = "Unattended or `--yes`: no test. Interactive: asks."
    assert {a or b for a, b in MODE_LABEL_PATTERN.findall(message)} == RUN_MODE_LABELS
    assert MODE_LABEL_PATTERN.findall("No labelled clauses here.") == []
