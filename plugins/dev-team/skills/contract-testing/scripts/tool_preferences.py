#!/usr/bin/env python3
"""Store and read the tool choices of the contract-testing skill.

    tool_preferences.py read    [--file <path>]
    tool_preferences.py write   --stack <key> [--file <path>] [--replace-unreadable]
                                '<test type>=<tool>' ...
    tool_preferences.py resolve [--file <path>] [--unattended]
                                --suggested '<test type>=<tool>' ...
                                [--detected '<test type>=<tool>' ...]
                                --listed '<test type>=<tool>,<tool>,...' ...

Every command prints one JSON object.

The preference file is `.claude/contract-testing-preferences.json`, relative to
the working directory unless `--file` names another path. The skill owns the
file. The `PREFERENCES_PATH` and `SCHEMA_VERSION` constants below are the only
place that holds the path and the version.

File schema, version 1:

    {"version": 1,
     "stack": "node",
     "choices": {"Spec lint": "tool-a", "Provider fuzzing": "tool-b"}}

`version` is the integer 1. `stack` is the stack key of the run that stored the
choices. `choices` maps a test type to the tool the user chose for it. A tool
and a stack key are plain tokens: a letter or digit first, then letters,
digits, `.`, `_`, or `-`. A reader ignores any other top-level key, so a later
writer may add fields.

A file is `unreadable` when it cannot be read as text, is not a regular file or
is larger than 64 KiB, is not valid JSON, is not an object, has a `version`
other than 1, or has a field of the wrong type or an unsafe value. A reader never trusts such a file and never changes it. An
absent file is `missing`, which is not a fault. `read` and `resolve` print the
`status` (`ok`, `missing`, or `unreadable`) and, for `unreadable`, a `reason`.
`write` refuses to replace an unreadable file and prints `written: false`,
unless `--replace-unreadable` is given. The flag is the only way any command
changes an unreadable file. A write goes to a temporary file in the same
directory and then replaces the target, so a failed write leaves the old file
whole and no temporary file behind.

The `resolve` command picks the tool of each test type that `--suggested`
names, in that order. Each `--detected` value is the first tool of the type that
`command -v` found; omit a type with no detected tool. Each `--listed` value is
every tool that the stack's table lists for the type. The rule is:

    stored   the tool in the file, when the table still lists it
    detected the first tool found on the PATH
    suggested the table's suggested row

A stored tool that the table no longer lists is dropped. The type then takes the
detected tool, else the suggested tool, and carries the flag
`stored-tool-not-listed` and the dropped tool in `storedTool`. A type with no
stored tool, or whose stored tool is dropped, has `ask` true in an interactive
run, so the skill asks for that type. An unattended run has `ask` false for
every type and names each `source`. An unreadable or missing file stores
nothing, so each type takes the detected or suggested tool. The object has
these keys:

    preferences  {"status": ..., "reason": ...} of the file
    choices      one object for each type: testType, tool, source (`stored`,
                 `detected`, or `suggested`), ask, flag, storedTool

Exit 0 when the file is `ok` or `missing`, or when `write` wrote it. Exit 1 when
the file is `unreadable` (`resolve` still prints every choice), when `write`
refuses to replace an unreadable file, or when the file cannot be written. Exit
2 means a usage fault, with nothing on stdout: a value that holds a control
character or text that a pipeline expands (the rules of pipeline_commands.py), a
tool or stack key that is not a plain token, or a type that `resolve` has no
`--suggested` or `--listed` value for.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from pipeline_commands import check_value

#: Where the skill keeps the choices, relative to the working directory.
PREFERENCES_PATH = ".claude/contract-testing-preferences.json"
#: The only schema version this script reads and writes.
SCHEMA_VERSION = 1
EXIT_UNREADABLE = 1
EXIT_FAULT = 2
STORED_NOT_LISTED = "stored-tool-not-listed"
#: A tool name or a stack key: nothing that a shell or a pipeline expands.
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
#: The size above which a file is unreadable, in bytes.
MAX_FILE_BYTES = 64 * 1024


class Status(str, Enum):
    OK = "ok"
    MISSING = "missing"
    UNREADABLE = "unreadable"


class Source(str, Enum):
    STORED = "stored"
    DETECTED = "detected"
    SUGGESTED = "suggested"


@dataclass(frozen=True)
class Loaded:
    status: Status
    reason: str | None = None
    stack: str | None = None
    choices: dict[str, str] = field(default_factory=dict)


def check_token(value: str, what: str) -> None:
    """Raises `ValueError` unless `value` is a plain token."""
    check_value(value)
    if not TOKEN.fullmatch(value):
        raise ValueError(f"{value!a}: {what} must be a plain token")


def _unreadable(reason: str) -> Loaded:
    return Loaded(Status.UNREADABLE, reason)


def _validate(stack: object, choices: dict) -> None:
    """Raises `ValueError` unless `stack` and `choices` are what a file may
    hold. A reader and a writer both apply it."""
    if not isinstance(stack, str) or not isinstance(choices, dict):
        raise ValueError("stack must be a string and choices an object")  # noqa: TRY004
    check_token(stack, "the stack key")
    for test_type, tool in choices.items():
        if not isinstance(tool, str) or not test_type:
            raise ValueError("every choice must map a test type to a tool name")
        check_value(test_type)
        check_token(tool, "a tool")


def _parse(text: str) -> Loaded:
    """The stored choices of `text`, or `unreadable` with the reason."""
    try:
        document = json.loads(text)
    except ValueError as fault:
        return _unreadable(f"not valid JSON: {fault}")
    if not isinstance(document, dict):
        return _unreadable("not a JSON object")
    version = document.get("version")
    if type(version) is not int or version != SCHEMA_VERSION:
        return _unreadable(f"schema version {version!a} is not {SCHEMA_VERSION}")
    stack, choices = document.get("stack"), document.get("choices")
    try:
        _validate(stack, choices)
    except ValueError as fault:
        return _unreadable(str(fault))
    return Loaded(Status.OK, None, stack, dict(choices))


def load(path: str | os.PathLike[str]) -> Loaded:
    """The stored choices at `path`. Only reads: it never changes the file."""
    try:
        file_stat = os.stat(path)
        if not stat.S_ISREG(file_stat.st_mode):
            return _unreadable("cannot be read: not a regular file")
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            return _unreadable(f"cannot be read: larger than {MAX_FILE_BYTES} bytes")
        text = data.decode("utf-8")
    except FileNotFoundError:
        return Loaded(Status.MISSING)
    except (OSError, UnicodeDecodeError) as fault:
        return _unreadable(f"cannot be read: {fault}")
    return _parse(text)


def save(
    path: str | os.PathLike[str],
    stack: str,
    choices: dict[str, str],
    replace_unreadable: bool = False,
) -> bool:
    """Writes the versioned file atomically and returns `True`. Returns `False`
    and leaves the file as it is when it is unreadable and `replace_unreadable`
    is false. Raises `ValueError` for a value that is not safe, and `OSError`
    when the file cannot be written."""
    _validate(stack, choices)
    if load(path).status is Status.UNREADABLE and not replace_unreadable:
        return False
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(
        {"version": SCHEMA_VERSION, "stack": stack, "choices": choices}, indent=2
    )
    handle, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(body + "\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return True


def _pick(stored: str | None, detected: str | None, suggested: str):
    """The tool and its source: stored, then detected, then suggested."""
    if stored:
        return stored, Source.STORED
    if detected:
        return detected, Source.DETECTED
    return suggested, Source.SUGGESTED


def resolve(
    stored: dict[str, str],
    detected: dict[str, str],
    suggested: dict[str, str],
    unattended: bool,
    stack_table_tools: dict[str, list[str]],
) -> list[dict[str, object]]:
    """The tool of each type of `suggested`, in its order, with its source.

    A stored tool that `stack_table_tools` does not list for its type is dropped
    and flagged `stored-tool-not-listed`. `ask` is true for a type that an
    interactive run must ask about: any type whose source is not `stored`.
    Raises `ValueError` for a type with no table row or a detected type that
    is not applicable."""
    unknown = sorted(set(detected) - set(suggested))
    if unknown:
        raise ValueError(f"detected tool for a type with no suggested tool: {unknown}")
    choices: list[dict[str, object]] = []
    for test_type, suggested_tool in suggested.items():
        if test_type not in stack_table_tools:
            raise ValueError(f"{test_type!a}: no listed tools")
        stored_tool = stored.get(test_type)
        dropped = (
            stored_tool
            if stored_tool not in (None, *stack_table_tools[test_type])
            else None
        )
        tool, source = _pick(
            None if dropped else stored_tool, detected.get(test_type), suggested_tool
        )
        choices.append(
            {
                "testType": test_type,
                "tool": tool,
                "source": source.value,
                "ask": not unattended and source is not Source.STORED,
                "flag": STORED_NOT_LISTED if dropped else None,
                "storedTool": dropped,
            }
        )
    return choices


def _pairs(values: list[str], what: str) -> dict[str, str]:
    """`<test type>=<value>` words as a mapping. Raises `ValueError`."""
    pairs: dict[str, str] = {}
    for value in values:
        check_value(value)
        test_type, separator, rest = value.partition("=")
        if not separator or not test_type or not rest:
            raise ValueError(f"{value!a}: {what} must be '<test type>=<value>'")
        pairs[test_type] = rest
    return pairs


def _tool_pairs(values: list[str], what: str) -> dict[str, str]:
    pairs = _pairs(values, what)
    for tool in pairs.values():
        check_token(tool, "a tool")
    return pairs


def _listed(values: list[str]) -> dict[str, list[str]]:
    listed = {k: v.split(",") for k, v in _pairs(values, "--listed").items()}
    for tools in listed.values():
        for tool in tools:
            check_token(tool, "a tool")
    return listed


def _preferences(loaded: Loaded) -> dict[str, object]:
    return {"status": loaded.status.value, "reason": loaded.reason}


def _run(args: argparse.Namespace) -> tuple[dict[str, object], int]:
    """The object to print and the exit code. Raises `ValueError` for a usage
    fault and `OSError` when the file cannot be written."""
    check_value(args.file)
    if args.command == "write":
        choices = _tool_pairs(args.choice, "a choice")
        written = save(args.file, args.stack, choices, args.replace_unreadable)
        after_write = load(args.file) if not written else Loaded(Status.OK)
        return (
            {"written": written, "preferences": _preferences(after_write)},
            0 if written else EXIT_UNREADABLE,
        )
    loaded = load(args.file)
    code = EXIT_UNREADABLE if loaded.status is Status.UNREADABLE else 0
    if args.command == "read":
        return {
            "preferences": _preferences(loaded),
            "stack": loaded.stack,
            "choices": loaded.choices,
        }, code
    chosen = resolve(
        loaded.choices,
        _tool_pairs(args.detected, "--detected"),
        _tool_pairs(args.suggested, "--suggested"),
        args.unattended,
        _listed(args.listed),
    )
    return {"preferences": _preferences(loaded), "choices": chosen}, code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n\n", maxsplit=1)[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("read", "print the stored choices"),
        ("write", "store the choices"),
        ("resolve", "pick the tool of each test type"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--file", default=PREFERENCES_PATH, help="preference file")
        if name == "write":
            command.add_argument("--stack", required=True, help="stack key of the run")
            command.add_argument(
                "--replace-unreadable",
                action="store_true",
                help="replace a file that cannot be read",
            )
            command.add_argument("choice", nargs="*", help="'<test type>=<tool>'")
        if name == "resolve":
            command.add_argument("--unattended", action="store_true")
            command.add_argument("--suggested", action="append", default=[])
            command.add_argument("--detected", action="append", default=[])
            command.add_argument("--listed", action="append", default=[])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result, code = _run(args)
    except ValueError as fault:
        print(f"tool_preferences.py: {fault}", file=sys.stderr)
        return EXIT_FAULT
    except OSError as fault:
        print(f"tool_preferences.py: cannot write: {fault}", file=sys.stderr)
        return EXIT_UNREADABLE
    print(json.dumps(result))
    return code


if __name__ == "__main__":
    sys.exit(main())
