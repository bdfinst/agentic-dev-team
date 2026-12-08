#!/usr/bin/env python3
"""Deterministic parts of the contract-testing report and rerun rules.

    contract_report.py result <status>...
    contract_report.py stamp <file> --comment '<template with {}>'
    contract_report.py state <file>
    contract_report.py tree record <root> <record>
    contract_report.py tree verify <root> <record> [--allow <path>]...

`result` prints the final line for a set of test statuses. `stamp` writes the
generated-file header. `state` prints `own`, `edited`, or `foreign`. `tree`
records the content hash of every tracked or non-ignored file, then verifies
that none of them changed. Exit 1 means a check failed. Exit 2 means a usage or
read fault. The rules are in references/report-and-rerun.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

RESULT_PREFIX = "contract-testing-result: "
#: Statuses that give `failed`, then `not-run`, in precedence order. A test
#: status or `TREE_CHANGED` from the first set beats the second.
FAILED_TOKENS = frozenset(
    {"vacuous", "contract-violation", "setup-error", "tree-changed"}
)
NOT_RUN_TOKENS = frozenset({"not-run"})
VERIFIED = "verified"
TEST_STATUSES = frozenset(
    {VERIFIED, "vacuous", "contract-violation", "setup-error", "not-run"}
)
TREE_CHANGED = "tree-changed"
HEADER_MARKER = "contract-testing generated sha256:"
HEADER_PATTERN = re.compile(re.escape(HEADER_MARKER) + r"([0-9a-f]{64})")
#: The header sits within the first lines, after a shebang or XML declaration.
HEADER_SEARCH_LINES = 3
MISSING = "missing"
EXIT_FAILED = 1
EXIT_FAULT = 2


def rollup(statuses: list[str]) -> str:
    """The result for `statuses`: `failed` over `not-run` over `passed`. No
    statuses at all gives `not-run`. Raises `ValueError` on an unknown status."""
    unknown = sorted(set(statuses) - TEST_STATUSES - {TREE_CHANGED})
    if unknown:
        raise ValueError(f"unknown status {unknown}")
    if FAILED_TOKENS & set(statuses):
        return "failed"
    return "not-run" if NOT_RUN_TOKENS & set(statuses) or not statuses else "passed"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def split_header(text: str) -> tuple[str | None, str]:
    """The header hash and the body below the header line. The hash is `None`
    when no header line sits in the first lines, and the body is then all of
    `text`. Line endings are normalised to `\\n` first."""
    lines = text.replace("\r\n", "\n").split("\n")
    for index, line in enumerate(lines[:HEADER_SEARCH_LINES]):
        found = HEADER_PATTERN.search(line)
        if found:
            return found.group(1), "\n".join(lines[index + 1 :])
    return None, "\n".join(lines)


def body_hash(body: str) -> str:
    return _sha256(body.encode("utf-8"))


def state(text: str) -> str:
    """`own` when the header hash matches the body, `edited` when it does not,
    `foreign` when there is no header."""
    recorded, body = split_header(text)
    if recorded is None:
        return "foreign"
    return "own" if recorded == body_hash(body) else "edited"


def stamp(text: str, comment: str) -> str:
    """`text` with its header line set to the hash of its body. `comment` holds
    one `{}` where the marker and hash go, such as `# {}`. An existing header
    line is replaced; otherwise the header becomes the first line."""
    _, body = split_header(text)
    header = comment.format(f"{HEADER_MARKER}{body_hash(body)}")
    return f"{header}\n{body}"


def _listed_files(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"],
        capture_output=True,
        check=True,
    ).stdout
    return sorted(p.decode("utf-8") for p in out.split(b"\0") if p)


def _file_hash(path: Path) -> str:
    return _sha256(path.read_bytes()) if path.is_file() else MISSING


def snapshot(root: Path) -> dict[str, str]:
    """Content hash of every tracked or non-ignored file under `root`."""
    return {name: _file_hash(root / name) for name in _listed_files(root)}


def _is_own(path: Path) -> bool:
    try:
        return state(path.read_text(encoding="utf-8")) == "own"
    except (OSError, UnicodeDecodeError):
        return False


def tree_problems(
    root: Path, before: dict[str, str], allowed: frozenset[str] = frozenset()
) -> list[str]:
    """One line per file that changed, vanished, or appeared since `before`,
    each with the command that restores it. A file in `allowed`, or one whose
    header matches its body now, is the skill's own and is skipped."""
    problems = []
    after = snapshot(root)
    for name in sorted(before.keys() | after.keys()):
        if name in allowed or _is_own(root / name):
            continue
        if before.get(name) == after.get(name):
            continue
        quoted = shlex.quote(name)
        if name not in before:
            problems.append(f"{name}: added during the run. Remove it: rm -- {quoted}")
        else:
            kind = (
                "deleted" if name not in after or after[name] == MISSING else "changed"
            )
            problems.append(
                f"{name}: {kind} during the run. Restore it: git checkout -- {quoted}"
            )
    return problems


def _cmd_result(args: argparse.Namespace) -> int:
    print(f"{RESULT_PREFIX}{rollup(args.statuses)}")
    return 0


def _cmd_stamp(args: argparse.Namespace) -> int:
    if args.comment.count("{}") != 1:
        raise ValueError("--comment must hold exactly one {}")
    args.file.write_text(
        stamp(args.file.read_text(encoding="utf-8"), args.comment), encoding="utf-8"
    )
    return 0


def _cmd_state(args: argparse.Namespace) -> int:
    print(state(args.file.read_text(encoding="utf-8")))
    return 0


def _cmd_tree(args: argparse.Namespace) -> int:
    if args.action == "record":
        args.record.parent.mkdir(parents=True, exist_ok=True)
        args.record.write_text(
            json.dumps(snapshot(args.root), indent=0), encoding="utf-8"
        )
        return 0
    before = json.loads(args.record.read_text(encoding="utf-8"))
    problems = tree_problems(args.root, before, frozenset(args.allow))
    for problem in problems:
        print(f"hard error: {problem}")
    return EXIT_FAILED if problems else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    result = commands.add_parser(
        "result", help="print the result line for test statuses"
    )
    result.add_argument("statuses", nargs="*", help=f"test statuses, or {TREE_CHANGED}")
    result.set_defaults(run=_cmd_result)
    stamper = commands.add_parser("stamp", help="write the generated-file header")
    stamper.add_argument("file", type=Path)
    stamper.add_argument(
        "--comment", required=True, help="comment template with one {}"
    )
    stamper.set_defaults(run=_cmd_stamp)
    status = commands.add_parser("state", help="print own, edited, or foreign")
    status.add_argument("file", type=Path)
    status.set_defaults(run=_cmd_state)
    tree = commands.add_parser("tree", help="record or verify file hashes")
    tree.add_argument("action", choices=["record", "verify"])
    tree.add_argument("root", type=Path)
    tree.add_argument("record", type=Path, help="JSON file that holds the hashes")
    tree.add_argument(
        "--allow", action="append", default=[], help="path the skill may change"
    )
    tree.set_defaults(run=_cmd_tree)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except (
        OSError,
        UnicodeDecodeError,
        ValueError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"contract_report: {error}", file=sys.stderr)
        return EXIT_FAULT


if __name__ == "__main__":
    raise SystemExit(main())
