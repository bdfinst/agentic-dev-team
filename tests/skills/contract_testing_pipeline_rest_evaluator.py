"""A reference evaluator for `references/rest/pipeline-commands.md`.

It prints the pipeline section of a REST run: one pre-merge command for each row
of the final tool table, and the scheduled live provider check when the run has
the consumer role. It takes every command from the tables of the reference files
and every pin from `tool-stacks.md`, passes each value that it fills in through
`pipeline_commands.quote_lines`, and writes nothing: a test records the tree
before the call and verifies it after.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    fenced_blocks,
    h2_section,
    headings_outside_code,
    section_outside_code,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from pipeline_commands import plan, quote_lines

REFS = PLUGIN_ROOT / "skills" / "contract-testing" / "references"
REST_DIR = REFS / "rest"
TOOL_STACKS = REFS / "tool-stacks.md"
MICROCKS_COMMANDS = REFS / "pipeline-commands.md"

PRE_MERGE_HEADER = "pre-merge (each command blocks the merge when it fails):"
LIVE_HEADER = "live provider check (runs on a schedule and blocks no merge):"
RECOMMENDED_HEADER = "recommended checks for {platform} (block nothing):"
NEUTRAL_PLATFORM = "any CI platform"
CHECK_NAMES = {
    "X-1": "Spec changes only through pull requests",
    "X-2": "Consumer double and provider test use the same spec version",
}
CONSUMER_TYPES = ("Consumer request validation", "Consumer tolerance")
#: The test types whose command runs the suggested tool, and where its table is.
TOOL_COMMAND_SOURCES = {
    "Spec lint": (REST_DIR / "pipeline-commands.md", "Lint commands", 3),
    "Breaking-change diff": (REST_DIR / "diff-tests.md", "Commands", 2),
    "Provider conformance": (REST_DIR / "provider-tests.md", "Commands", 2),
    "Provider fuzzing": (REST_DIR / "fuzz-tests.md", "Commands", 2),
}
NO_CONSUMER_DIFF = (
    "no command: the consumer diff filters by the call list, "
    "and no script runs that filter"
)
UNPINNED_URL = ("http://", "https://")
LOCAL_COPY = "<local copy of the pinned spec>"


@dataclass(frozen=True)
class Run:
    stack: str
    roles: tuple[str, ...]
    rows: tuple[tuple[str, str], ...]
    spec: str = "specs/orders.yaml"
    baseline_spec: str | None = None
    seed: int = 42
    generated: dict[str, tuple[str, str]] = field(default_factory=dict)
    pinned_spec: str = "specs/orders.yaml"
    service: str = "Orders:1.4.0"
    spec_version: str | None = "v1.4.0"
    operations: tuple[str, ...] = ()
    include_writes: tuple[str, ...] = ()


def _code(cell: str) -> str:
    return cell.strip("`")


def _heading_table(path: Path, title: str, level: int) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    body = section_outside_code(
        text,
        rf"^{'#' * level} {re.escape(title)}$",
        boundary_pattern=rf"^#{{1,{level}}} ",
    )
    return table_rows(body)


def _stack_commands(path: Path, title: str, level: int) -> dict[str, str]:
    return {
        _code(row["Stack"]): _code(row["Command"])
        for row in _heading_table(path, title, level)
    }


def tool_stacks_section(stack: str) -> str:
    """The section of tool-stacks for `stack`, or `cli` when it has none."""
    text = TOOL_STACKS.read_text(encoding="utf-8")
    return stack if stack in headings_outside_code(text, 2) else "cli"


def _tool_rows(section: str) -> list[dict[str, str]]:
    return table_rows(h2_section(TOOL_STACKS.read_text(encoding="utf-8"), section))


def _suggested_tool(section: str, test_type: str) -> str:
    (row,) = (
        r
        for r in _tool_rows(section)
        if r["Test type"] == test_type and r["Role"] == "suggested"
    )
    return row["Tool"]


def _pin(section: str, test_type: str, tool: str) -> str:
    (row,) = (
        r
        for r in _tool_rows(section)
        if r["Test type"] == test_type and r["Tool"] == tool
    )
    return row["Pin"]


def _fill(command: str, values: dict[str, str]) -> str:
    """`command` with each placeholder of `values` replaced by its value, passed
    through the quote command. A placeholder that `values` lacks stays."""
    for placeholder, value in values.items():
        (word,) = quote_lines([value])
        command = command.replace(placeholder, word)
    return command


def _tool_command(run: Run, test_type: str, tool: str) -> str:
    if test_type == "Breaking-change diff" and "provider" not in run.roles:
        return NO_CONSUMER_DIFF
    section = tool_stacks_section(run.stack)
    if tool != _suggested_tool(section, test_type):
        return f"no command known for {tool}"
    path, title, level = TOOL_COMMAND_SOURCES[test_type]
    command = _stack_commands(path, title, level)[section]
    values = {
        "<spec>": run.spec,
        "<pin>": _pin(section, test_type, tool),
        "<seed>": str(run.seed),
    }
    if run.baseline_spec is not None:
        values["<baseline-spec>"] = run.baseline_spec
    return _fill(command, values)


def _consumer_command(run: Run, test_type: str) -> str:
    commands = _stack_commands(
        REST_DIR / "pipeline-commands.md", "Consumer test commands", 3
    )
    if run.stack not in commands:
        return f"no command known for stack {run.stack}"
    file, name = run.generated[test_type]
    directory = "./" + file.rpartition("/")[0]
    return _fill(
        commands[run.stack],
        {"<file>": file, "<name>": name, "<dir>": directory},
    )


def _platform(target: Path) -> dict[str, str]:
    """The row of the Platforms table that the files of `target` select: the
    one row whose Detect paths exist, else the neutral row."""
    rows = _heading_table(REST_DIR / "pipeline-commands.md", "Platforms", 3)
    detected = [
        row
        for row in rows
        if any(
            (target / path).exists() for path in re.findall(r"`([^`]+)`", row["Detect"])
        )
    ]
    if len(detected) == 1:
        return detected[0]
    (neutral,) = (row for row in rows if row["Platform"] == NEUTRAL_PLATFORM)
    return neutral


def _x2_command(run: Run) -> str:
    (block,) = fenced_blocks(
        (REST_DIR / "pipeline-commands.md").read_text(encoding="utf-8"), "x2-command"
    )
    command = block.strip()
    if run.spec_version is None:
        return command
    (version,) = quote_lines([run.spec_version])
    return command.replace("<consumer spec version>", version)


def _recommended(platform: dict[str, str], run: Run) -> list[str]:
    cells = {"X-1": platform["X-1 cell"], "X-2": platform["X-2 cell"]}
    cells["X-2"] = cells["X-2"].replace("<command>", _x2_command(run))
    return [
        RECOMMENDED_HEADER.format(platform=platform["Platform"]),
        *(f"{check} ({CHECK_NAMES[check]}): {cells[check]}" for check in cells),
    ]


def _pre_merge(run: Run) -> list[str]:
    lines = [PRE_MERGE_HEADER]
    for test_type, tool in run.rows:
        if test_type in CONSUMER_TYPES:
            command = _consumer_command(run, test_type)
        else:
            command = _tool_command(run, test_type, tool)
        lines.append(f"{test_type}: {command}")
    return lines


def _live_check(run: Run, platform: dict[str, str]) -> list[str] | None:
    if "consumer" not in run.roles:
        return None
    planned = plan(list(run.operations), list(run.include_writes))
    if not planned["scheduled"]:
        return [LIVE_HEADER, f"no scheduled command: {planned['reason']}"]
    (block,) = fenced_blocks(
        MICROCKS_COMMANDS.read_text(encoding="utf-8"), "scheduled-command"
    )
    if run.pinned_spec.startswith(UNPINNED_URL):
        artifact = f"{LOCAL_COPY}:true"
    else:
        (artifact,) = quote_lines([f"{run.pinned_spec}:true"])
    (service,) = quote_lines([run.service])
    command = (
        block.replace("<artifact path>", artifact)
        .replace("<service>:<version>", service)
        .replace("<runner>", "OPEN_API_SCHEMA")
        .replace("<filteredOperations>", str(planned["filteredOperations"]))
        .replace("<expected>", str(planned["expected"]))
    )
    return [
        LIVE_HEADER,
        f"trigger: {platform['Trigger']}",
        *command.rstrip("\n").splitlines(),
    ]


def pipeline_section(target: Path, run: Run) -> str:
    platform = _platform(target)
    sections = [_pre_merge(run)]
    live = _live_check(run, platform)
    if live is not None:
        sections.append(live)
    sections.append(_recommended(platform, run))
    return "\n\n".join("\n".join(lines) for lines in sections) + "\n"
