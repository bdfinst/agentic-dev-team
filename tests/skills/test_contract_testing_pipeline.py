"""contract-testing/references/pipeline-commands.md and the shipped
`pipeline_commands` script: the pre-merge command per stack, the scheduled
verification template, the write-method table, and the operation filter.

The template tests run the printed guard and the printed loop under `bash -c`
with a stand-in `microcks` on PATH that records each call and its arguments, so
no test reaches a network or starts a container."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    fenced_blocks,
    flag_listed_in_help,
    h2_section,
    help_text,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

import pipeline_commands
from pipeline_commands import (
    NOT_HTTP,
    NOT_REST,
    NOTHING_TO_RUN,
    WRITE_EXCLUDED,
    main,
    plan,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
PIPELINE_FILE = SKILL_DIR / "references" / "pipeline-commands.md"
REPORT_FILE = SKILL_DIR / "references" / "report-and-rerun.md"
SCRIPT = "skills/contract-testing/scripts/pipeline_commands.py"

TEMPLATE_TAG = "scheduled-command"
ENDPOINT_VAR = "CONTRACT_TARGET_URL"
ENV_VARS = [
    ENDPOINT_VAR,
    "MICROCKS_URL",
    "MICROCKS_CLIENT_ID",
    "MICROCKS_CLIENT_SECRET",
]
PLACEHOLDERS = {
    "<artifact path>",
    "<service>",
    "<version>",
    "<runner>",
    "<filteredOperations>",
    "<expected>",
}
STACKS = ["spring-boot", "node", "go", "dotnet", "cli"]
UNCOVERED_REASONS = [
    "no examples",
    "unsupported artifact type",
    "runner not available for the stack",
    "tool missing",
    "role not selected",
    "skipped by user",
]
READ_METHODS = ["GET", "HEAD"]
WRITE_METHODS = ["POST", "PUT", "PATCH", "DELETE"]
SIX_METHODS = [
    "GET /orders",
    "HEAD /orders/{id}",
    "POST /orders",
    "PUT /orders/{id}",
    "PATCH /orders/{id}",
    "DELETE /orders/{id}",
]
HOST_PATTERN = re.compile(
    r"https?://|\blocalhost\b|\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[\w-]+(?:\.[\w-]+)+\.(?:com|net|org|io|dev|local|internal)\b|\b[\w.-]+:\d{2,5}\b",
    re.IGNORECASE,
)
PLACEHOLDER_PATTERN = re.compile(r"<[A-Za-z]+(?: [A-Za-z]+)*>")
GUARD_PATTERN = re.compile(r'^: "\$\{([A-Z_]+):\?[^}]+\}"$')
GUARD_LINES = ["set -euo pipefail", *(f': "${{{v}:?set {v}}}"' for v in ENV_VARS)]

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="bash not found")


@pytest.fixture(scope="module")
def pipeline_text() -> str:
    return PIPELINE_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def template(pipeline_text) -> str:
    blocks = fenced_blocks(pipeline_text, TEMPLATE_TAG)
    assert len(blocks) == 1
    return blocks[0]


# --- the template, parsed ----------------------------------------------------


def literal_hosts(text: str) -> list[str]:
    """Each literal host, URL, or address in `text`."""
    return HOST_PATTERN.findall(text)


def env_var_problems(text: str) -> list[str]:
    """Why `text` does not take its endpoint and credentials from the four
    named variables: a variable outside the set, a missing variable, or a
    literal host."""
    problems = [f"literal host {host!r}" for host in literal_hosts(text)]
    used = set(re.findall(r"\$\{?([A-Z][A-Z_]+)", text)) - {"TMPDIR"}
    problems += [f"unnamed variable {name}" for name in sorted(used - set(ENV_VARS))]
    problems += [f"unused variable {name}" for name in ENV_VARS if name not in used]
    return problems


def guard_problems(text: str) -> list[str]:
    """Why the unset-endpoint guard is not first: a command that precedes a
    guard line, or a variable with no guard line."""
    lines = [line for line in text.splitlines() if line.strip()]
    guards = [
        index for index, line in enumerate(lines) if GUARD_PATTERN.match(line.strip())
    ]
    guarded = {GUARD_PATTERN.match(lines[index]).group(1) for index in guards}
    problems = [f"no guard for {name}" for name in ENV_VARS if name not in guarded]
    first_command = next(
        (i for i, line in enumerate(lines) if "microcks" in line.split()[:1]), None
    )
    if first_command is not None and guards and guards[-1] > first_command:
        problems.append("a guard follows the first microcks command")
    return problems


def test_template_takes_endpoint_and_credentials_only_from_the_named_variables(
    template,
):
    assert env_var_problems(template) == []


def test_env_var_check_fails_a_template_with_a_literal_url():
    literal = 'microcks test "svc:1" https://api.example.com OPEN_API_SCHEMA\n'
    fixed = literal.replace("https://api.example.com", '"$CONTRACT_TARGET_URL"')
    assert [p for p in env_var_problems(literal) if p.startswith("literal")] != []
    assert [p for p in env_var_problems(fixed) if p.startswith("literal")] == []


def test_env_var_check_fails_a_template_with_an_unnamed_variable():
    assert "unnamed variable API_URL" in env_var_problems(
        'x "$API_URL" ' + " ".join(ENV_VARS)
    )


def test_template_guards_every_variable_before_the_first_microcks_command(template):
    assert guard_problems(template) == []


# contract-pin: command: the template opens with the strict shell line and the four guards
def test_template_starts_with_the_strict_shell_line_then_the_guards(template):
    assert template.splitlines()[: len(GUARD_LINES)] == GUARD_LINES


def test_guard_check_fails_a_template_that_contacts_a_host_before_the_guard():
    late = "microcks test x\n" + "\n".join(GUARD_LINES[1:])
    assert guard_problems(late) == ["a guard follows the first microcks command"]


def test_guard_check_fails_a_template_with_no_endpoint_guard():
    missing = "\n".join(line for line in GUARD_LINES if ENDPOINT_VAR not in line)
    assert guard_problems(missing) == [f"no guard for {ENDPOINT_VAR}"]


def test_template_holds_exactly_the_named_placeholders(template):
    assert set(PLACEHOLDER_PATTERN.findall(template)) == PLACEHOLDERS


def test_variable_table_names_the_variables_the_template_uses(pipeline_text):
    section = h2_section(pipeline_text, "Scheduled verification command")
    names = [row["Variable"].strip("`") for row in table_rows(section)]
    assert names == ENV_VARS


# --- the template, run under bash --------------------------------------------


def render(template: str, **values: str) -> str:
    """`template` with each placeholder replaced. Keys are the placeholder
    names with spaces as underscores."""
    text = template
    for name in PLACEHOLDERS:
        key = re.sub(r"\W+", "_", name.strip("<>")).strip("_")
        text = text.replace(name, values.get(key, "x"))
    return text


def run_script(
    tmp_path: Path,
    script: str,
    env: dict[str, str],
    output: str = "",
    test_exit: int = 0,
):
    """Run `script` under `bash -c`. A stand-in `microcks` records each call in
    `calls` and prints `output` for a `test` call, which exits `test_exit`.
    Returns `(code, stderr, calls)`. `calls` holds `CONTACT <command>` lines;
    `argv_of` reads the arguments."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "calls"
    fake = bin_dir / "microcks"
    fake.write_text(
        '#!/bin/sh\necho "CONTACT $1" >> "$CALLS"\n'
        'for word in "$@"; do printf "%s\\037" "$word" >> "$CALLS.argv"; done\n'
        'echo >> "$CALLS.argv"\n'
        'if [ "$1" = test ]; then printf "%s" "$SHIM_OUTPUT"; exit "${SHIM_EXIT:-0}"; fi\n',
        encoding="utf-8",
    )
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    environment = {
        k: v for k, v in os.environ.items() if k not in ENV_VARS and k != "CALLS"
    }
    environment.update(
        env,
        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        CALLS=str(calls),
        SHIM_OUTPUT=output,
        SHIM_EXIT=str(test_exit),
        TMPDIR=str(tmp_path),
    )
    done = subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
        timeout=60,
    )
    seen = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return done.returncode, done.stderr, seen


ALL_SET = {name: f"value-of-{name}" for name in ENV_VARS}


@needs_bash
@pytest.mark.parametrize("unset", ENV_VARS)
def test_unset_variable_exits_non_zero_before_any_microcks_call(
    tmp_path, template, unset
):
    env = {k: v for k, v in ALL_SET.items() if k != unset}
    code, stderr, calls = run_script(tmp_path, render(template), env)
    assert code != 0
    assert unset in stderr
    assert calls == []


@needs_bash
def test_run_check_fails_a_template_without_the_endpoint_guard(tmp_path, template):
    unguarded = template.replace(GUARD_LINES[1], ":")
    env = {k: v for k, v in ALL_SET.items() if k != ENDPOINT_VAR}
    _, _, calls = run_script(tmp_path, render(unguarded), env)
    assert "CONTACT import" in calls


def argv_of(tmp_path: Path, command: str) -> list[str]:
    """The arguments of the stand-in's first `command` call, command included."""
    lines = (tmp_path / "calls.argv").read_text(encoding="utf-8").splitlines()
    calls = [line.split("\x1f")[:-1] for line in lines]
    return next(call for call in calls if call[0] == command)


def script_json(*args: str) -> dict:
    done = subprocess.run(
        [sys.executable, str(PLUGIN_ROOT / SCRIPT), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


def printed_script(template: str, operations: list[str], writes: list[str]) -> dict:
    """The rendered template for `operations`, with the operation plan."""
    picked = plan(operations, writes)
    script = render(
        template,
        service="Orders",
        version="1.0.0",
        runner="OPEN_API_SCHEMA",
        filteredOperations=picked["filteredOperations"],
        expected=picked["expected"],
    )
    return {"script": script, "picked": picked}


def pass_lines(operations: list[str]) -> str:
    """Runner output in the form that the runtime transcript records: each
    `[PASS]` line is indented."""
    return "".join(f"  [PASS] {op}\n" for op in operations)


@needs_bash
def test_printed_command_passes_when_every_expected_operation_has_a_pass_line(
    tmp_path, template
):
    printed = printed_script(template, SIX_METHODS, ["POST /orders"])
    output = pass_lines(printed["picked"]["operations"])
    code, _, calls = run_script(tmp_path, printed["script"], ALL_SET, output)
    assert (code, calls) == (0, ["CONTACT import", "CONTACT test"])


@needs_bash
def test_printed_command_sends_the_endpoint_the_filter_and_the_credentials_to_microcks(
    tmp_path, template
):
    printed = printed_script(template, SIX_METHODS, ["POST /orders"])
    run_script(tmp_path, printed["script"], ALL_SET, pass_lines(["GET /orders"]))
    call = argv_of(tmp_path, "test")
    flags = dict(zip(call[4::2], call[5::2], strict=False))
    assert call[1:4] == [
        "Orders:1.0.0",
        f"value-of-{ENDPOINT_VAR}",
        "OPEN_API_SCHEMA",
    ]
    assert flags == {
        "--microcksURL": "value-of-MICROCKS_URL",
        "--waitFor": "30sec",
        "--keycloakClientId": "value-of-MICROCKS_CLIENT_ID",
        "--keycloakClientSecret": "value-of-MICROCKS_CLIENT_SECRET",
        "--filteredOperations": json.dumps(
            printed["picked"]["operations"], separators=(",", ":")
        ),
    }


@needs_bash
def test_printed_command_fails_when_an_expected_operation_is_absent_from_the_output(
    tmp_path, template
):
    printed = printed_script(template, SIX_METHODS, ["POST /orders"])
    output = pass_lines(printed["picked"]["operations"][:-1])
    code, stderr, _ = run_script(tmp_path, printed["script"], ALL_SET, output)
    assert code != 0
    assert "operation not tested: POST /orders" in stderr


@needs_bash
def test_a_pass_line_for_a_longer_path_does_not_satisfy_a_shorter_expected_path(
    tmp_path, template
):
    printed = printed_script(template, ["GET /orders", "GET /orders/{id}"], [])
    output = pass_lines(["GET /orders/{id}"])
    code, stderr, _ = run_script(tmp_path, printed["script"], ALL_SET, output)
    assert code != 0
    assert "operation not tested: GET /orders\n" in stderr


@needs_bash
def test_printed_command_stops_when_the_microcks_test_call_fails(tmp_path, template):
    printed = printed_script(template, ["GET /orders"], [])
    code, stderr, _ = run_script(
        tmp_path,
        printed["script"],
        ALL_SET,
        output=pass_lines(["GET /orders"]),
        test_exit=1,
    )
    assert code != 0
    assert "operation not tested" not in stderr


# --- the write-method table ---------------------------------------------------


def method_classes(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    """The methods of each class in the Operations table."""
    return {row["Class"]: [m.strip() for m in row["Method"].split(",")] for row in rows}


def operations_rows(pipeline_text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(pipeline_text, "Operations"))


def method_table_problems(rows: list[dict[str, str]]) -> list[str]:
    """Why the Operations table is not GET and HEAD as read plus POST, PUT,
    PATCH, and DELETE as write."""
    expected = {"read": READ_METHODS, "write": WRITE_METHODS}
    found = method_classes(rows)
    return [
        f"{name}: {found.get(name)} differs from {methods}"
        for name, methods in expected.items()
        if found.get(name) != methods
    ]


def test_method_table_lists_get_and_head_as_read_and_exactly_four_writes(
    pipeline_text,
):
    assert method_table_problems(operations_rows(pipeline_text)) == []


def test_method_table_check_fails_a_table_with_a_missing_write_method():
    rows = [
        {"Method": "GET, HEAD", "Class": "read"},
        {"Method": "POST, PUT, DELETE", "Class": "write"},
    ]
    assert method_table_problems(rows) == [
        "write: ['POST', 'PUT', 'DELETE'] differs from ['POST', 'PUT', 'PATCH', 'DELETE']"
    ]


def test_script_and_table_agree_on_the_write_methods(pipeline_text):
    classes = method_classes(operations_rows(pipeline_text))
    assert list(pipeline_commands.WRITE_METHODS) == classes["write"]
    assert list(pipeline_commands.READ_METHODS) == classes["read"]


def test_operations_section_prints_the_script_call_with_the_include_writes_flag(
    pipeline_text,
):
    section = h2_section(pipeline_text, "Operations")
    calls = [
        c for c in re.findall(r"`([^`]+)`", section) if "pipeline_commands.py" in c
    ]
    assert [flag_listed_in_help("--include-writes", c) for c in calls] == [True]


def test_script_lists_the_include_writes_flag_in_its_help():
    assert flag_listed_in_help("--include-writes", help_text(SCRIPT, "operations"))


# --- the operation filter -----------------------------------------------------


def test_six_methods_without_include_writes_keep_only_get_and_head():
    picked = plan(SIX_METHODS, [])
    assert picked["operations"] == ["GET /orders", "HEAD /orders/{id}"]
    assert picked["scheduled"] is True


def test_filter_argument_is_a_quoted_json_array_of_verb_path_names():
    picked = plan(SIX_METHODS, [])
    assert picked["filteredOperations"] == '\'["GET /orders","HEAD /orders/{id}"]\''
    assert picked["expected"] == "'GET /orders' 'HEAD /orders/{id}'"


def test_a_named_post_is_included_with_the_read_operations_only():
    picked = plan(SIX_METHODS, ["POST /orders"])
    assert picked["operations"] == ["GET /orders", "HEAD /orders/{id}", "POST /orders"]
    assert [o["operation"] for o in picked["excluded"]] == [
        "PUT /orders/{id}",
        "PATCH /orders/{id}",
        "DELETE /orders/{id}",
    ]
    assert {o["reason"] for o in picked["excluded"]} == {WRITE_EXCLUDED}


def test_an_include_name_matches_whatever_the_case_of_its_verb():
    assert plan(SIX_METHODS, ["post /orders"])["operations"][-1] == "POST /orders"


def test_an_unknown_name_is_reported_and_left_out():
    picked = plan(SIX_METHODS, ["POST /orders", "POST /nothing"])
    assert picked["unknown"] == ["POST /nothing"]
    assert "POST /nothing" not in picked["operations"]
    assert picked["operations"][-1] == "POST /orders"


def test_a_read_operation_named_in_include_writes_is_reported_as_unknown():
    picked = plan(SIX_METHODS, ["GET /orders"])
    assert picked["unknown"] == ["GET /orders"]
    assert picked["operations"].count("GET /orders") == 1


def test_post_only_artifact_with_no_include_prints_no_scheduled_command():
    picked = plan(["POST /orders"], [])
    assert (picked["scheduled"], picked["reason"], picked["operations"]) == (
        False,
        NOTHING_TO_RUN,
        [],
    )
    assert picked["excluded"] == [
        {"operation": "POST /orders", "reason": WRITE_EXCLUDED}
    ]


def test_post_only_artifact_with_an_unknown_include_prints_no_scheduled_command():
    picked = plan(["POST /orders"], ["POST /nothing"])
    assert (picked["scheduled"], picked["unknown"]) == (False, ["POST /nothing"])


def test_post_only_artifact_with_the_post_named_prints_a_scheduled_command():
    picked = plan(["POST /orders"], ["POST /orders"])
    assert (picked["scheduled"], picked["operations"]) == (True, ["POST /orders"])


def test_an_operation_that_is_not_http_is_left_out_with_its_reason():
    picked = plan(["SUBSCRIBE orders", "OPTIONS /orders", "GET /orders"], [])
    assert picked["operations"] == ["GET /orders"]
    assert {o["reason"] for o in picked["excluded"]} == {NOT_HTTP}


def test_a_repeated_operation_is_listed_once():
    assert plan(["GET /a", "GET /a"], [])["operations"] == ["GET /a"]


def test_command_prints_the_plan_as_one_json_object(capsys):
    assert (
        main(["operations", "--include-writes", "POST /orders, PUT /x", *SIX_METHODS])
        == 0
    )
    printed = json.loads(capsys.readouterr().out)
    assert printed["operations"] == ["GET /orders", "HEAD /orders/{id}", "POST /orders"]
    assert printed["unknown"] == ["PUT /x"]


def test_command_run_as_a_process_prints_the_same_plan():
    printed = script_json(
        "operations", "--include-writes", "POST /orders", *SIX_METHODS
    )
    assert printed == plan(SIX_METHODS, ["POST /orders"])


# --- the pre-merge command ----------------------------------------------------


def pre_merge_rows(pipeline_text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(pipeline_text, "Pre-merge command"))


def wrapped_placeholders(command: str) -> list[str]:
    """Each `<...>` placeholder of `command` that sits inside quotes. The quote
    command supplies the quoting, so a wrapped placeholder is double-quoted."""
    return re.findall(r"[\"']<[^<>\n]+>[\"']", command)


def test_pre_merge_table_has_one_row_for_each_stack_of_the_run(
    pipeline_text,
):
    assert [row["Stack"] for row in pre_merge_rows(pipeline_text)] == STACKS


def test_pre_merge_commands_leave_quoting_to_the_quote_command(pipeline_text):
    commands = [
        code
        for row in pre_merge_rows(pipeline_text)
        for code in re.findall(r"`([^`]+)`", row["Command"])
    ]
    assert [c for c in commands if wrapped_placeholders(c)] == []


def test_placeholder_check_fails_a_command_that_wraps_a_placeholder_in_quotes():
    assert wrapped_placeholders('npm test -- "<files>"') == ['"<files>"']
    assert wrapped_placeholders("npm test -- <files>") == []


# contract-pin: command: pre-merge commands start from the target directory
def test_the_section_prints_cd_to_the_target(pipeline_text):
    section = h2_section(pipeline_text, "Pre-merge command")
    assert "`cd <target>`" in section


# --- links and the write boundary ---------------------------------------------


def link_targets(text: str) -> list[str]:
    return re.findall(r"\]\(([^)]+)\)", text)


def test_report_layout_and_skill_link_to_the_pipeline_commands_reference():
    layout = h2_section(REPORT_FILE.read_text(encoding="utf-8"), "Layout")
    row = next(r for r in table_rows(layout) if r["Section"] == "Pipeline commands")
    assert "pipeline-commands.md" in link_targets(row["Content"])
    assert "references/pipeline-commands.md" in link_targets(
        SKILL_FILE.read_text(encoding="utf-8")
    )


# contract-pin: path: link to the write boundary that forbids pipeline edits
def test_pipeline_reference_links_the_write_boundary_that_forbids_editing_pipelines(
    pipeline_text,
):
    assert "report-and-rerun.md#write-boundary" in link_targets(pipeline_text)
    assert re.search(
        r"^## Write boundary$", REPORT_FILE.read_text(encoding="utf-8"), re.MULTILINE
    )


def test_write_operation_excluded_shows_in_the_pipeline_section_not_in_coverage(
    pipeline_text,
):
    coverage = h2_section(REPORT_FILE.read_text(encoding="utf-8"), "Coverage")
    reasons = [row["Reason"] for row in table_rows(coverage)]
    assert reasons == UNCOVERED_REASONS
    assert WRITE_EXCLUDED in h2_section(pipeline_text, "Operations")


# --- stdin input, quoting, and non-REST artifacts -----------------------------


def run_cli(*args: str, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(PLUGIN_ROOT / SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def test_operations_read_from_stdin_give_the_same_plan_as_arguments():
    done = run_cli(
        "operations",
        "--include-writes",
        "POST /orders",
        "-",
        stdin="\n".join(SIX_METHODS),
    )
    assert json.loads(done.stdout) == plan(SIX_METHODS, ["POST /orders"])


@needs_bash
def test_quote_prints_one_shell_word_for_each_line():
    hostile = 'it\'s "y";z & | < > ( ) * ?'
    done = run_cli("quote", stdin=f"Orders API:1.0.0\n{hostile}\n")
    words = done.stdout.splitlines()
    assert words[0] == "'Orders API:1.0.0'"
    echoed = subprocess.run(
        ["bash", "-c", f"printf '%s\\n' {words[1]}"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert echoed.stdout.rstrip("\n") == hostile


def test_quote_gives_a_crlf_line_the_word_without_the_carriage_return():
    done = run_cli("quote", stdin="Orders\r\nBilling\r\n")
    assert (done.returncode, done.stdout.splitlines()) == (0, ["Orders", "Billing"])


def test_quote_rejects_a_carriage_return_at_the_end_of_input_with_no_line_break():
    done = run_cli("quote", stdin="Orders\r")
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii("Orders\r") in done.stderr


# Each character is one that `str.splitlines` treats as a line break, or a
# control, bidi, or separator character that could forge a line of output.
UNSAFE_CHARS = [
    "\x01",
    "\x0b",
    "\x0c",
    "\x1c",
    "\x1d",
    "\x1e",
    "\x7f",
    "\x85",
    "\x9f",
    "\r",
    "\u2028",
    "\u2029",
    "\u200b",
    "\u202e",
]


@pytest.mark.parametrize("char", UNSAFE_CHARS)
def test_quote_rejects_a_value_with_a_control_or_line_break_character(char):
    done = run_cli("quote", stdin=f"a{char}b\n")
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii(f"a{char}b") in done.stderr


@pytest.mark.parametrize("char", UNSAFE_CHARS)
def test_operations_from_stdin_reject_a_line_with_a_control_or_line_break_character(
    char,
):
    done = run_cli("operations", "-", stdin=f"GET /a{char}POST /b\n")
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii(f"GET /a{char}POST /b") in done.stderr


@pytest.mark.parametrize(
    "value",
    [
        "$(id)",
        "`id`",
        "${{ secrets.TOKEN }}",
        "{{ x }}",
        "a}}b",
        "$(var)",
        "a$b",
        "<<pipeline.git.branch>>",
        "a<<b",
        "a>>b",
        "GET /x\\u0027;id;\\u0027",
    ],
)
def test_quote_rejects_a_value_that_a_pipeline_would_expand(value):
    done = run_cli("quote", stdin=f"{value}\n")
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii(value) in done.stderr


@pytest.mark.parametrize(
    "operation",
    [
        "GET /a/${{ secrets.TOKEN }}",
        "GET /a/$(id)",
        "GET /a/`id`",
        "GET /{{x}}",
        "GET /x<<pipeline.git.branch>>",
        "GET /x\\u0027;id;\\u0027",
    ],
)
def test_operations_reject_a_name_that_a_pipeline_would_expand(operation):
    done = run_cli("operations", operation)
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii(operation) in done.stderr


def test_operations_reject_an_include_writes_name_that_a_pipeline_would_expand():
    done = run_cli("operations", "--include-writes", "POST /a/$(id)", "GET /a")
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii("POST /a/$(id)") in done.stderr


@pytest.mark.parametrize("char", ["\x85", "\x1c", "\u2028", "\x0b"])
def test_include_writes_rejects_a_name_with_a_character_that_strip_would_remove(char):
    done = run_cli("operations", "--include-writes", f"POST /a{char}", "GET /a")
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii(f"POST /a{char}") in done.stderr


@pytest.mark.parametrize("char", ["\x85", "\x1c", "\u2028"])
def test_include_writes_rejects_a_blank_item_that_holds_only_such_a_character(char):
    done = run_cli("operations", "--include-writes", f"POST /a,{char}", "GET /a")
    assert (done.returncode, done.stdout) == (2, "")


@pytest.mark.parametrize("char", ["\x85", "\x1c", "\u2028"])
def test_operations_from_stdin_reject_a_line_that_holds_only_such_a_character(char):
    done = run_cli("operations", "-", stdin=f"GET /a\n{char}\n")
    assert (done.returncode, done.stdout) == (2, "")
    assert ascii(char) in done.stderr


def test_a_blank_stdin_line_of_plain_spaces_is_still_skipped():
    done = run_cli("operations", "-", stdin="GET /a\n   \n")
    assert json.loads(done.stdout)["operations"] == ["GET /a"]


def test_a_path_template_with_single_braces_is_not_rejected():
    done = run_cli("operations", "GET /orders/{id}")
    assert (done.returncode, json.loads(done.stdout)["operations"]) == (
        0,
        ["GET /orders/{id}"],
    )


@pytest.mark.skipif(sys.platform == "win32", reason="a socket stdin is POSIX-only")
@pytest.mark.parametrize("args", [("quote",), ("operations", "-")])
def test_a_stdin_that_never_reaches_eof_is_refused_not_waited_on(args):
    """A socket stdin, as under the Bash tool, never ends; the script exits 2
    with no stdout instead of blocking."""
    reader, writer = socket.socketpair()
    try:
        done = subprocess.run(
            [sys.executable, str(PLUGIN_ROOT / SCRIPT), *args],
            stdin=reader,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
    finally:
        reader.close()
        writer.close()
    assert (done.returncode, done.stdout) == (2, "")
    assert "stdin never reaches EOF" in done.stderr


def test_an_artifact_with_no_rest_operation_prints_no_scheduled_command_and_says_so():
    picked = plan(["SUBSCRIBE orders-created"], [])
    assert (picked["scheduled"], picked["reason"]) == (False, NOT_REST)


def test_quote_section_prints_the_quote_call_of_the_script(pipeline_text):
    section = h2_section(pipeline_text, "Quoting")
    calls = [
        c for c in re.findall(r"`([^`]+)`", section) if "pipeline_commands.py" in c
    ]
    assert [c.rsplit(" ", 1)[-1] for c in calls] == ["quote"]
