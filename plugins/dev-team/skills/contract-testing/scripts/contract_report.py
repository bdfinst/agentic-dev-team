#!/usr/bin/env python3
"""Deterministic parts of the contract-testing report and rerun rules.

    contract_report.py result <status>...
    contract_report.py stamp <file> --comment '<template with {}>'
    contract_report.py state <file>
    contract_report.py tree record <root> <record>
    contract_report.py tree verify <root> <record> [--allow <path>]...
        [--generated-root <dir>]... [--interrupted]
    contract_report.py scratch remove <root> <dir>

`result` prints the final line for a set of test statuses. `stamp` writes the
generated-file header. `state` prints `own`, `edited`, or `foreign`. `tree`
records the content hash of every tracked or non-ignored file, then verifies
that none of them changed. A new or changed file that carries its own header is
skipped only under a `--generated-root`, and never when it is a pipeline file, even when `--allow` names it.
`scratch remove` deletes the scratch directory after
it checks that the directory is safe to delete. Exit 1 means a check failed.
Exit 2 means a usage or read fault. The rules are in
references/report-and-rerun.md.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path, PurePath, PurePosixPath

from git_env import git_env

RESULT_PREFIX = "contract-testing-result: "
VERIFIED = "verified"
NOT_RUN = "not-run"
TREE_CHANGED = "tree-changed"
TEST_STATUSES = frozenset(
    {VERIFIED, "vacuous", "contract-violation", "setup-error", NOT_RUN}
)
#: A status in this set gives `failed`. It outranks `NOT_RUN`, which outranks
#: `passed`.
FAILED_STATUSES = frozenset(
    {"vacuous", "contract-violation", "setup-error", TREE_CHANGED}
)
HEADER_MARKER = "contract-testing generated sha256:"
HEADER_PATTERN = re.compile(re.escape(HEADER_MARKER) + r"([0-9a-f]{64})")
#: The header sits within the first lines, after a shebang or XML declaration.
HEADER_SEARCH_LINES = 3
#: A first line that starts with one of these stays above the header.
PREAMBLE_STARTS = ("#!", "<?xml")
BOM = "﻿"
OWN, EDITED, FOREIGN = "own", "edited", "foreign"
MISSING = "missing"
SCRATCH_NAME = "contract-testing-scratch"
#: A name that is, or sits under, one of these is a pipeline file. A header
#: never excuses a change to it.
PIPELINE_DIRS = (
    ".github/workflows",
    ".github/actions",
    ".circleci",
    ".buildkite",
    ".gitlab",
)
PIPELINE_FILES = frozenset(
    {
        ".gitlab-ci.yml",
        "Jenkinsfile",
        "azure-pipelines.yml",
        "azure-pipelines.yaml",
        "bitbucket-pipelines.yml",
        ".travis.yml",
        ".drone.yml",
    }
)
#: A generated root may not be, or sit under, a directory with this name.
PIPELINE_ROOT_NAMES = frozenset({".github", ".circleci", ".buildkite", ".gitlab"})
#: Unicode categories of a character that can forge a line of output or change
#: how it reads: control, format (bidi, zero width), and line or paragraph
#: separator.
UNSAFE_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})
INTERRUPTED_CLEAN = "previous run interrupted: tree verified unchanged"
EXIT_FAILED = 1
EXIT_FAULT = 2
CHUNK_BYTES = 1 << 20
#: The header check reads at most this many characters of a file.
HEADER_PREFIX_CHARS = 4096


def rollup(statuses: list[str]) -> str:
    """The result for `statuses`: `failed` over `not-run` over `passed`. No
    statuses at all gives `not-run`. Raises `ValueError` on an unknown status."""
    seen = set(statuses)
    unknown = sorted(seen - TEST_STATUSES - {TREE_CHANGED})
    if unknown:
        raise ValueError(f"unknown status {unknown}")
    if seen & FAILED_STATUSES:
        return "failed"
    if not seen or NOT_RUN in seen:
        return NOT_RUN
    return "passed"


def body_hash(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def split_header(text: str) -> tuple[str | None, str]:
    """The header hash and the body below the header line. The hash is `None`
    when no header line sits in the first lines, and the body is then all of
    `text`. Line endings are normalised to `\\n` first."""
    _, found, body = _split(text.replace("\r\n", "\n"))
    return found, body


def _split(text: str) -> tuple[list[str], str | None, str]:
    """The lines above the header, the header hash, and the body, for text with
    `\\n` line endings."""
    lines = text.split("\n")
    for index, line in enumerate(lines[:HEADER_SEARCH_LINES]):
        found = HEADER_PATTERN.search(line)
        if found:
            return lines[:index], found.group(1), "\n".join(lines[index + 1 :])
    return [], None, text


def state(text: str) -> str:
    """`own` when the header hash matches the body, `edited` when it does not,
    `foreign` when there is no header."""
    recorded, body = split_header(text)
    if recorded is None:
        return FOREIGN
    return OWN if recorded == body_hash(body) else EDITED


def stamp(text: str, comment: str) -> str:
    """`text` with its header line set to the hash of its body. `comment` holds
    one `{}` where the marker and hash go, such as `# {}`. An existing header
    line is replaced; otherwise the header goes first, or after a shebang or XML
    declaration. A byte order mark and the line ending style stay as they are."""
    newline = "\r\n" if "\r\n" in text else "\n"
    bom = BOM if text.startswith(BOM) else ""
    above, found, body = _split(text.removeprefix(BOM).replace("\r\n", "\n"))
    if found is None and body.startswith(PREAMBLE_STARTS):
        first, _, body = body.partition("\n")
        above = [first]
    header = comment.replace("{}", f"{HEADER_MARKER}{body_hash(body)}", 1)
    return bom + "\n".join([*above, header, body]).replace("\n", newline)


def _git_names(root: Path, *flags: str) -> set[str]:
    listing = subprocess.run(
        ["git", "-C", str(root), "ls-files", *flags, "-z"],
        capture_output=True,
        check=False,
        env=git_env(),
    )
    if listing.returncode:
        raise ValueError(
            f"git ls-files failed: {listing.stderr.decode(errors='replace')}"
        )
    return {os.fsdecode(p) for p in listing.stdout.split(b"\0") if p}


def _file_hash(path: Path) -> str:
    """The content hash of a regular file, the link text of a symbolic link, or
    `MISSING`. A link is never followed, so a path outside the repo is never read."""
    if path.is_symlink():
        return "link:" + os.readlink(path)
    if not path.is_file():
        return MISSING
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _read_text(path: Path) -> str:
    """The text of `path` with its line endings as they are. `stamp` and
    `state` read the same way, so a stamped file reads back as `own`."""
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def _write_atomic(path: Path, text: str) -> None:
    """Replace `path` with `text` in one step, so a kill leaves either the old
    file or the new one. An existing file keeps its permission bits."""
    _refuse_symlink(path)
    mode = path.stat().st_mode & 0o7777 if path.exists() else None
    # A unique, exclusively created temporary file cannot be a planted link.
    handle, pending = tempfile.mkstemp(
        dir=path.parent, prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as pending_file:
            pending_file.write(text)
        if mode is not None:
            os.chmod(pending, mode)
        os.replace(pending, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(pending)
        raise


def _is_own(path: Path) -> bool:
    """Whether `path` is a generated file whose header matches its body. A file
    with no header marker in its first lines is read no further than
    `HEADER_PREFIX_CHARS`."""
    if path.is_symlink():
        return False
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            prefix = handle.read(HEADER_PREFIX_CHARS)
            first_lines = prefix.split("\n")[:HEADER_SEARCH_LINES]
            if not any(HEADER_MARKER in line for line in first_lines):
                return False
            return state(prefix + handle.read()) == OWN
    except (OSError, UnicodeDecodeError):
        return False


def snapshot(root: Path) -> dict[str, dict[str, object]]:
    """For every tracked or non-ignored file under `root`: its content hash,
    whether it is generated by the skill, and whether git can restore it (it is
    tracked and had no uncommitted edit)."""
    tracked = _git_names(root)
    dirty = _git_names(root, "-m")
    return {
        name: {
            "sha256": _file_hash(root / name),
            "own": _is_own(root / name),
            "restorable": name in tracked and name not in dirty,
        }
        for name in sorted(_git_names(root, "-co", "--exclude-standard"))
    }


def _load_record(path: Path) -> dict[str, dict[str, object]]:
    record = json.loads(path.read_text(encoding="utf-8"))
    well_formed = isinstance(record, dict) and all(
        isinstance(entry, dict)
        and isinstance(entry.get("sha256"), str)
        and isinstance(entry.get("own"), bool)
        and isinstance(entry.get("restorable"), bool)
        for entry in record.values()
    )
    if not well_formed:
        raise ValueError(f"{path}: not a hash record")
    return record


def _allowed_name(root: Path, value: str) -> str:
    """`value` as the root-relative POSIX name that `git ls-files` prints."""
    path = Path(value)
    if path.is_absolute():
        path = path.resolve().relative_to(root.resolve())
    return PurePath(os.path.normpath(path)).as_posix()


def _generated_root(root: Path, value: str) -> str:
    """`value` as a root-relative POSIX directory below the repo root. Raises
    `ValueError` for a value that covers the whole repo or leaves it."""
    name = _allowed_name(root, value) if value else "."
    if name == "." or name == ".." or name.startswith("../"):
        raise ValueError(
            f"--generated-root {value!r} must name a directory inside the repo"
        )
    if PIPELINE_ROOT_NAMES & set(PurePosixPath(name).parts):
        raise ValueError(
            f"--generated-root {value!r} is, or sits under, a pipeline directory"
        )
    return name


def _is_pipeline_file(name: str) -> bool:
    """Whether `name` is a CI or pipeline definition, in any directory."""
    parts = PurePosixPath(name).parts
    if parts[-1] in PIPELINE_FILES:
        return True
    return any(
        parts[start : start + len(PurePosixPath(directory).parts)]
        == PurePosixPath(directory).parts
        for directory in PIPELINE_DIRS
        for start in range(len(parts))
    )


def _under(name: str, roots: frozenset[str]) -> bool:
    return any(name == root or name.startswith(root + "/") for root in roots)


def has_unsafe_character(text: str) -> bool:
    """Whether `text` holds a control, bidi, zero-width, or separator character."""
    return any(unicodedata.category(char) in UNSAFE_CATEGORIES for char in text)


REMOVE = "remove"
RESTORE = "restore"


def _describe(root: Path, name: str, problem: str, fix: str | None) -> str:
    """One problem line. `fix` is `restore`, `remove`, or `None` for a file that
    git cannot restore. The command names `root`, so it acts on the right file
    from any directory. A name with an unsafe character is shown escaped and
    gets no command, so it cannot forge a line of output."""
    root = root.absolute()
    if has_unsafe_character(name) or has_unsafe_character(str(root)):
        return f"{name!a}: {problem}. Fix it by hand."
    quoted = shlex.quote(name)
    if fix is None:
        return f"{quoted}: {problem}. Git cannot restore it."
    if fix == REMOVE:
        return f"{quoted}: {problem}. Remove it: rm -- {shlex.quote(str(root / name))}"
    return (
        f"{quoted}: {problem}. Restore it: "
        f"git -C {shlex.quote(str(root))} --literal-pathspecs checkout -- {quoted}"
    )


def tree_problems(
    root: Path,
    before: dict[str, dict[str, object]],
    allowed: frozenset[str] = frozenset(),
    *,
    generated_roots: frozenset[str] = frozenset(),
    interrupted: bool = False,
) -> list[str]:
    """One line per file that changed, vanished, or appeared since `before`,
    each with the command that restores it when git can. A file in `allowed` is
    skipped, and a pipeline file never is. A generated file, one whose header
    matches its body now, is skipped too when it is new or was generated before
    and sits under `generated_roots` and is not a pipeline file; a hand-written
    or edited file never becomes generated by being stamped. `interrupted` words each line for a record that
    an earlier run left."""
    during = "since the interrupted run" if interrupted else "during the run"
    problems = []
    after = snapshot(root)
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        if old and new and old["sha256"] == new["sha256"]:
            continue
        if name in allowed and not _is_pipeline_file(name):
            continue
        if (
            new
            and new["own"]
            and (old is None or old["own"])
            and _under(name, generated_roots)
            and not _is_pipeline_file(name)
        ):
            continue
        if old is None:
            problems.append(_describe(root, name, f"added {during}", REMOVE))
            continue
        kind = "deleted" if new is None or new["sha256"] == MISSING else "changed"
        fix = RESTORE if old["restorable"] else None
        problems.append(_describe(root, name, f"{kind} {during}", fix))
    return problems


def _cmd_result(args: argparse.Namespace) -> int:
    print(f"{RESULT_PREFIX}{rollup(args.statuses)}")
    return 0


def _refuse_symlink(path: Path) -> None:
    if path.is_symlink():
        raise ValueError(f"{path} is a symbolic link; write to a real file")


def _cmd_stamp(args: argparse.Namespace) -> int:
    if args.comment.count("{}") != 1:
        raise ValueError("--comment must hold exactly one {}")
    _refuse_symlink(args.file)
    _write_atomic(args.file, stamp(_read_text(args.file), args.comment))
    return 0


def _cmd_state(args: argparse.Namespace) -> int:
    print(state(_read_text(args.file)))
    return 0


def _cmd_tree_record(args: argparse.Namespace) -> int:
    _refuse_symlink(args.record_path)
    args.record_path.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(
        args.record_path, json.dumps(snapshot(args.root), sort_keys=True, indent=1)
    )
    return 0


def _cmd_tree_verify(args: argparse.Namespace) -> int:
    before = _load_record(args.record_path)
    allowed = {_allowed_name(args.root, value) for value in args.allow}
    # A record outside the repo is never listed, so it needs no entry.
    with contextlib.suppress(ValueError):
        allowed.add(_allowed_name(args.root, str(args.record_path)))
    roots = frozenset(
        _generated_root(args.root, value) for value in args.generated_root
    )
    problems = tree_problems(
        args.root,
        before,
        frozenset(allowed),
        generated_roots=roots,
        interrupted=args.interrupted,
    )
    for problem in problems:
        print(f"hard error: {problem}")
    if not problems and args.interrupted:
        print(INTERRUPTED_CLEAN)
    return EXIT_FAILED if problems else 0


def _cmd_scratch_remove(args: argparse.Namespace) -> int:
    """Delete `dir` only when it is the scratch directory: a real directory
    named `SCRATCH_NAME`, strictly inside `root`, that git ignores."""
    root, target = args.root.resolve(), args.dir
    if not target.exists() and not target.is_symlink():
        return 0
    if target.is_symlink() or not target.is_dir():
        raise ValueError(f"{target} is not a real directory")
    resolved = target.resolve()
    if (
        target.name != SCRATCH_NAME
        or resolved == root
        or not resolved.is_relative_to(root)
    ):
        raise ValueError(f"{target} is not a {SCRATCH_NAME} directory inside {root}")
    check_ignore = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "-q", "--", str(resolved)],
        capture_output=True,
        check=False,
        env=git_env(),
    )
    if check_ignore.returncode:
        raise ValueError(f"{target} is not ignored by git")
    shutil.rmtree(resolved)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n\n", maxsplit=1)[0]
    )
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
    state_parser = commands.add_parser("state", help="print own, edited, or foreign")
    state_parser.add_argument("file", type=Path)
    state_parser.set_defaults(run=_cmd_state)
    tree = commands.add_parser("tree", help="record or verify file hashes")
    actions = tree.add_subparsers(dest="action", required=True)
    record_parser = actions.add_parser("record", help="record the hash of every file")
    record_parser.add_argument("root", type=Path)
    record_parser.add_argument(
        "record_path",
        metavar="record",
        type=Path,
        help="JSON file that holds the hashes",
    )
    record_parser.set_defaults(run=_cmd_tree_record)
    verify = actions.add_parser("verify", help="check the files against a record")
    verify.add_argument("root", type=Path)
    verify.add_argument(
        "record_path",
        metavar="record",
        type=Path,
        help="JSON file that holds the hashes",
    )
    verify.add_argument(
        "--allow", action="append", default=[], help="path the skill may change"
    )
    verify.add_argument(
        "--generated-root",
        action="append",
        default=[],
        help="directory the skill wrote generated files into",
    )
    verify.add_argument(
        "--interrupted",
        action="store_true",
        help="the record is from an interrupted run",
    )
    verify.set_defaults(run=_cmd_tree_verify)
    scratch = commands.add_parser("scratch", help="remove the scratch directory")
    scratch.add_argument("action", choices=["remove"])
    scratch.add_argument("root", type=Path)
    scratch.add_argument("dir", type=Path)
    scratch.set_defaults(run=_cmd_scratch_remove)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError) as error:
        print(f"contract_report: {error}", file=sys.stderr)
        return EXIT_FAULT


if __name__ == "__main__":
    raise SystemExit(main())
