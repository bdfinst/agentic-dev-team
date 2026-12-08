"""contract-testing/references/pipeline-commands.md and the shipped
`pipeline_commands` script: the pre-merge command per stack, the scheduled
verification template, the write-method table, and the operation filter.

The template tests run the printed guard and the printed loop under `bash -c`
with a stand-in `microcks` on PATH that records each call, so no test reaches
a network or starts a container."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pipeline_commands
import pytest
from pipeline_commands import (
    NOT_HTTP,
    NOTHING_TO_RUN,
    WRITE_EXCLUDED,
    main,
    plan,
)
from skill_doc_helpers import (
    PLUGIN_ROOT,
    fenced_blocks,
    flag_listed_in_help,
    h2_section,
    help_text,
    table_rows,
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
PLACEHOLDER_PATTERN = re.compile(r"<[^<>\s][^<>\n]*>")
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


def test_template_starts_with_the_strict_shell_line_then_the_guards(template):
    assert template.splitlines()[: len(GUARD_LINES)] == GUARD_LINES


def test_guard_check_fails_a_template_that_contacts_a_host_before_the_guard():
    late = "microcks test x\n" + "\n".join(GUARD_LINES[1:])
    assert guard_problems(late) == ["a guard follows the first microcks command"]


def test_guard_check_fails_a_template_with_no_endpoint_guard():
    missing = "\n".join(line for line in GUARD_LINES if ENDPOINT_VAR not in line)
    assert guard_problems(missing) == [f"no guard for {ENDPOINT_VAR}"]


def test_template_holds_exactly_the_five_placeholders(template):
    assert set(PLACEHOLDER_PATTERN.findall(template)) == PLACEHOLDERS


def test_variable_table_names_the_variables_the_template_uses(pipeline_text, template):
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


def run_script(tmp_path: Path, script: str, env: dict[str, str], output: str = ""):
    """Run `script` under `bash -c`. A stand-in `microcks` records each call in
    `calls` and prints `output` for a `test` call. Returns `(code, stderr,
    calls)`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    calls = tmp_path / "calls"
    fake = bin_dir / "microcks"
    fake.write_text(
        '#!/bin/sh\necho "CONTACT $1" >> "$CALLS"\n'
        'if [ "$1" = test ]; then printf "%s" "$SHIM_OUTPUT"; fi\n',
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
    assert (code != 0, unset in stderr, calls) == (True, True, [])


@needs_bash
def test_run_check_fails_a_template_without_the_endpoint_guard(tmp_path, template):
    unguarded = template.replace(GUARD_LINES[1], ":")
    env = {k: v for k, v in ALL_SET.items() if k != ENDPOINT_VAR}
    _, _, calls = run_script(tmp_path, render(unguarded), env)
    assert "CONTACT import" in calls


@needs_bash
def test_guard_snippet_alone_stops_before_a_following_network_command(tmp_path):
    snippet = "\n".join([*GUARD_LINES, "echo CONTACT"])
    env = {k: v for k, v in ALL_SET.items() if k != ENDPOINT_VAR}
    done = subprocess.run(
        ["bash", "-c", snippet],
        capture_output=True,
        text=True,
        env={"PATH": os.environ["PATH"], **env},
        check=False,
        timeout=60,
    )
    assert (done.returncode != 0, "CONTACT" in done.stdout) == (True, False)


@needs_bash
def test_guard_snippet_run_check_fails_when_the_guard_is_removed(tmp_path):
    snippet = "set -euo pipefail\necho CONTACT"
    done = subprocess.run(
        ["bash", "-c", snippet],
        capture_output=True,
        text=True,
        env={"PATH": os.environ["PATH"]},
        check=False,
        timeout=60,
    )
    assert "CONTACT" in done.stdout


def script_json(*args: str) -> dict:
    done = subprocess.run(
        [sys.executable, str(PLUGIN_ROOT / SCRIPT), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


@needs_bash
def test_printed_command_passes_when_every_expected_operation_has_a_pass_line(
    tmp_path, template
):
    picked = plan(SIX_METHODS, ["POST /orders"])
    script = render(
        template,
        filteredOperations=picked["filteredOperations"],
        expected=picked["expected"],
    )
    output = "".join(f"[PASS] {op}\n" for op in picked["operations"])
    code, _, calls = run_script(tmp_path, script, ALL_SET, output)
    assert (code, calls) == (0, ["CONTACT import", "CONTACT test"])


@needs_bash
def test_printed_command_fails_when_an_expected_operation_is_absent_from_the_output(
    tmp_path, template
):
    picked = plan(SIX_METHODS, ["POST /orders"])
    script = render(
        template,
        filteredOperations=picked["filteredOperations"],
        expected=picked["expected"],
    )
    output = "".join(f"[PASS] {op}\n" for op in picked["operations"][:-1])
    code, stderr, _ = run_script(tmp_path, script, ALL_SET, output)
    assert (code != 0, "operation not tested: POST /orders" in stderr) == (True, True)


@needs_bash
def test_printed_command_fails_on_a_filter_that_matched_nothing(tmp_path, template):
    picked = plan(["GET /orders"], [])
    script = render(
        template,
        filteredOperations=picked["filteredOperations"],
        expected=picked["expected"],
    )
    code, _, _ = run_script(tmp_path, script, ALL_SET, output="")
    assert code != 0


# --- the write-method table ---------------------------------------------------


def method_classes(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    """The methods of each class in the Operations table."""
    return {row["Class"]: [m.strip() for m in row["Method"].split(",")] for row in rows}


def operations_rows(pipeline_text: str) -> list[dict[str, str]]:
    return table_rows(h2_section(pipeline_text, "Operations"))


def test_method_table_lists_get_and_head_as_read_and_exactly_four_writes(
    pipeline_text,
):
    assert method_classes(operations_rows(pipeline_text)) == {
        "read": READ_METHODS,
        "write": WRITE_METHODS,
    }


def test_method_table_check_fails_a_table_with_a_missing_write_method():
    rows = [
        {"Method": "GET, HEAD", "Class": "read"},
        {"Method": "POST, PUT, DELETE", "Class": "write"},
    ]
    assert method_classes(rows)["write"] != WRITE_METHODS


def test_script_and_table_agree_on_the_write_methods():
    assert list(pipeline_commands.WRITE_METHODS) == WRITE_METHODS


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


def unquoted_placeholders(command: str) -> list[str]:
    """Each `<...>` placeholder of `command` that is not inside quotes."""
    stripped = re.sub(r'"[^"]*"|\'[^\']*\'', "", command)
    return PLACEHOLDER_PATTERN.findall(stripped)


def test_pre_merge_table_has_one_row_for_each_stack_key_of_tool_detection(
    pipeline_text,
):
    assert [row["Stack"] for row in pre_merge_rows(pipeline_text)] == STACKS


def test_pre_merge_commands_quote_every_selection_placeholder(pipeline_text):
    commands = [
        code
        for row in pre_merge_rows(pipeline_text)
        for code in re.findall(r"`([^`]+)`", row["Command"])
    ]
    offenders = {
        c: unquoted_placeholders(c)
        for c in commands
        if set(unquoted_placeholders(c)) - {"<runner>"}
    }
    assert offenders == {}


def test_placeholder_check_fails_an_unquoted_target():
    assert unquoted_placeholders("cd <target> && npm test") == ["<target>"]


# contract-pin: command: pre-merge commands start from the quoted target
def test_the_section_prints_cd_to_the_quoted_target(pipeline_text):
    section = h2_section(pipeline_text, "Pre-merge command")
    assert 'cd "<target>"' in section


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
    assert WRITE_EXCLUDED not in reasons
    assert WRITE_EXCLUDED in h2_section(pipeline_text, "Operations")


def test_include_writes_flag_line_scopes_the_flag_to_the_scheduled_command():
    skill = SKILL_FILE.read_text(encoding="utf-8")
    line = next(l for l in skill.splitlines() if l.startswith("- `--include-writes"))
    assert "scheduled" in line
