#!/usr/bin/env python3
"""Pick the operations that the scheduled verification command runs.

    pipeline_commands.py operations [--include-writes '<op,...>'] [<op> ... | -]
    pipeline_commands.py quote

Each `<op>` is an operation of the contract artifact, named `VERB /path`. A
single `-` reads the operations from stdin, one for each line, so that
artifact text never becomes a shell word. The `operations` command prints one
JSON object. The scheduled command runs every GET and HEAD
operation, plus each write operation (POST, PUT, PATCH, DELETE) that
`--include-writes` names. The object has these keys:

    operations          the operations that the scheduled command runs
    filteredOperations  `operations` as a shell-quoted JSON array
    expected            `operations` as shell-quoted words, for a loop
    excluded            each operation left out, with its reason
    unknown             each named write that is not a write operation of the
                        artifact; it is left out
    scheduled           false when there is nothing to run
    reason              why no scheduled command is printed, else null

The `quote` command reads one value for each stdin line and prints each value
as one shell word, in the same order. Lines end at `\\n` only, and a `\\r` before
it is dropped. Both commands exit 2, and print nothing, when a value holds a
control, bidi, or separator character, or text that a pipeline expands: `$`, a
backtick, `{{`, `}}`, `<<`, or `>>`. Exit 2 means a usage fault. The rules are in
references/pipeline-commands.md.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
import unicodedata
from pathlib import Path

_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.append(str(_HOOKS_LIB_DIR))

from stdin_guard import read_stdin_or_exit  # type: ignore[import-not-found]

# The guard's refusal names this to say how to avoid stdin: a shell redirect.
STDIN_AVOIDING_FLAG = "<"

READ_METHODS = ("GET", "HEAD")
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
WRITE_EXCLUDED = "write operation excluded"
NOT_HTTP = "not an HTTP read or write operation"
NOTHING_TO_RUN = "no read operation and no named write operation"
NOT_REST = "no REST operation: the scheduled command covers REST operations only"
EXIT_FAULT = 2
#: Unicode categories of a character that can forge a line of output or change
#: how it reads: control, format (bidi, zero width), and line or paragraph
#: separator.
UNSAFE_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})
#: Text that a CI system expands, such as `${{ x }}`, `$(var)`, a backtick, or
#: the CircleCI `<<pipeline.parameters.x>>`.
EXPANDED_TEXT = ("$", "`", "{{", "}}", "<<", ">>")
OPERATION = re.compile(r"([A-Za-z]+)\s+(/\S*)")


def normalize(name: str) -> str | None:
    """`name` as `VERB /path` with an upper-case verb, or `None` when it does
    not have that form."""
    found = OPERATION.fullmatch(name.strip())
    return f"{found.group(1).upper()} {found.group(2)}" if found else None


def _verb(operation: str) -> str:
    return operation.partition(" ")[0]


def _no_scheduled_reason(excluded: list[dict[str, str]]) -> str:
    """Why nothing runs: every operation is not a REST operation, or no
    operation is a read or a named write."""
    if excluded and all(item["reason"] == NOT_HTTP for item in excluded):
        return NOT_REST
    return NOTHING_TO_RUN


def has_unsafe_character(text: str) -> bool:
    """Whether `text` holds a control, bidi, zero-width, or separator character."""
    return any(unicodedata.category(char) in UNSAFE_CATEGORIES for char in text)


def check_value(value: str) -> None:
    """Raises `ValueError` naming `value` when it holds an unsafe character or
    text that a pipeline expands."""
    if has_unsafe_character(value):
        raise ValueError(f"{value!a}: the value holds a control character")
    if any(text in value for text in EXPANDED_TEXT):
        raise ValueError(f"{value!a}: the value holds text that a pipeline expands")


def split_lines(text: str) -> list[str]:
    """The lines of `text`, split at `\\n` only. One `\\r` before the break is
    dropped, and a final break adds no empty line."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def _canonical(name: str) -> str:
    """`name` as `VERB /path`, or stripped when it does not have that form."""
    return normalize(name) or name.strip()


def _select(
    operations: list[str], include_writes: list[str]
) -> tuple[list[str], list[dict[str, str]], list[str]]:
    """The operations that the scheduled command runs, each operation left out
    with its reason, and each named write that is no write of the artifact."""
    kept: list[str] = []
    excluded: list[dict[str, str]] = []
    writes: list[str] = []
    named = {_canonical(name) for name in include_writes}
    for name in operations:
        operation = normalize(name)
        if operation is None:
            excluded.append({"operation": name, "reason": NOT_HTTP})
        elif operation in kept or operation in writes:
            continue
        elif _verb(operation) in READ_METHODS:
            kept.append(operation)
        elif _verb(operation) in WRITE_METHODS:
            writes.append(operation)
            if operation in named:
                kept.append(operation)
            else:
                excluded.append({"operation": operation, "reason": WRITE_EXCLUDED})
        else:
            excluded.append({"operation": operation, "reason": NOT_HTTP})
    unknown = [
        name
        for name in dict.fromkeys(
            _canonical(item) for item in include_writes if item.strip()
        )
        if name not in writes
    ]
    return kept, excluded, unknown


def _render(
    kept: list[str], excluded: list[dict[str, str]], unknown: list[str]
) -> dict[str, object]:
    """The JSON object of the `operations` command, with each operation as a
    shell-quoted word."""
    return {
        "operations": kept,
        "filteredOperations": shlex.quote(json.dumps(kept, separators=(",", ":"))),
        "expected": " ".join(shlex.quote(operation) for operation in kept),
        "excluded": excluded,
        "unknown": unknown,
        "scheduled": bool(kept),
        "reason": None if kept else _no_scheduled_reason(excluded),
    }


def plan(operations: list[str], include_writes: list[str]) -> dict[str, object]:
    """The operations of the scheduled command and everything left out. Raises
    `ValueError` for a name that `check_value` rejects."""
    for value in (*operations, *include_writes):
        check_value(value)
    return _render(*_select(operations, include_writes))


def _split_names(value: str) -> list[str]:
    """The comma-separated names of `value`. Each raw item is checked before it
    is stripped, so a character that `strip` removes cannot hide."""
    items = value.split(",")
    for item in items:
        check_value(item)
    return [item.strip() for item in items if item.strip()]


def _stdin_operations() -> list[str]:
    """The non-blank lines of stdin. Each raw line is checked before the blank
    lines are dropped."""
    lines = split_lines(read_stdin_or_exit(STDIN_AVOIDING_FLAG))
    for line in lines:
        check_value(line)
    return [line for line in lines if line.strip()]


def quote_lines(lines: list[str]) -> list[str]:
    """Each value of `lines` as one shell word. A value that `check_value`
    rejects raises `ValueError`."""
    for line in lines:
        check_value(line)
    return [shlex.quote(line) for line in lines]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n\n", maxsplit=1)[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    picked = commands.add_parser("operations", help="pick the scheduled operations")
    picked.add_argument(
        "--include-writes",
        default="",
        help="comma-separated write operations to include, as 'VERB /path'",
    )
    picked.add_argument(
        "operation", nargs="*", help="an artifact operation, or - to read stdin"
    )
    commands.add_parser("quote", help="print each stdin line as one shell word")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "quote":
            words = quote_lines(split_lines(read_stdin_or_exit(STDIN_AVOIDING_FLAG)))
            print("\n".join(words))
            return 0
        if args.operation == ["-"]:
            args.operation = _stdin_operations()
        result = plan(args.operation, _split_names(args.include_writes))
    except ValueError as fault:
        print(f"pipeline_commands.py: {fault}", file=sys.stderr)
        return EXIT_FAULT
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
