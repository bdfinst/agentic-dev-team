#!/usr/bin/env python3
"""Focus list for a code review: what a change removed, and what it left unclassified.

A reviewer reading a diff sees what was added. The risk that hides in a diff
is what was taken away: a deleted guard clause, a dropped validation, a removed
fallback. This script reads the diff against a base revision and lists every
hunk that deleted lines, together with the name of the function the deletion
sat in, so a reviewer can check what that function no longer protects against.

Output (stdout, exit 0), one JSON object:

- `removed`: `[{file, oldStart, oldEnd, function, lines, truncated}]` for each
  hunk with at least one removed line and a nameable enclosing function.
  `lines` holds the deleted lines verbatim, capped at
  `MAX_REMOVED_LINES_PER_HUNK`; `truncated` is true when the cap cut lines.
- `callers`: `[{symbol, sites, truncated}]`, sorted by symbol, one per changed
  symbol: the enclosing function of every hunk (old side for removals, new
  side for additions) and every name defined on a changed line. `sites` is
  each `git grep -w` hit for the symbol as `{file, line, text}` (`text`
  untrimmed), in git's order, except hits on
  lines the diff added and definition lines of the symbol itself. `sites` is
  capped at `MAX_CALL_SITES_PER_SYMBOL`; `truncated` is true only when more
  hits than that remain. A symbol nobody calls has empty `sites`.
- `unclassified`: `[{file, oldStart, oldEnd, newStart, newEnd, lines,
  truncated}]` for each hunk with no nameable function. `lines` holds the
  hunk's changed lines with a `-` or `+` prefix, same cap as `removed`. A side
  with no lines (a pure addition has no old side) reports `null` for both of
  its bounds.

A hunk with only added lines inside a function is in neither list: it has a
function, and nothing was removed.

## Which content is read

`--base` is passed to `git diff` unchanged. Old-side content comes from the
diff's `index <old>..<new>` blob id. New-side content comes from the `<new>`
blob when git has it (a committed change), and from the working-tree file
otherwise (an uncommitted change). Call sites are searched in the working tree,
except when `--base` is a range (`A..B` or `A...B`): then they are searched in
the right-hand revision (`HEAD` when it is empty), so line numbers match the
diff even when the working tree has moved on.

## How the enclosing function is found

The old side of the file is searched for a hunk that removed lines; the new
side is searched for a hunk that only added lines. If the hunk's first
non-blank line is itself a definition, that definition is the answer.
Otherwise the search walks backward from the hunk to the nearest definition
line indented strictly less than that first line. Passing any other line
indented less than the current threshold lowers the threshold to that indent
(the hunk sits inside that block), and passing one at column 0 ends the search
with no function, so a block under `if __name__ == "__main__":` or a top-level
object literal never borrows the function above it. A line starting with `)`
closes a multi-line signature and does not lower the threshold. Python (`def`, `async def`, `class`) and
JavaScript/TypeScript (`function name(`, `name = (...) =>`,
`name = function`, `name(...) {`, `async name(...) {`) definitions are
recognised. No match means the hunk is unclassified.

Binary files and submodule changes are skipped. Any git failure writes the error to stderr, leaves
stdout empty, and exits 2; so does a `--base` value that starts with `-`.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field

#: Longest run of lines reported per hunk. A hunk that deletes more is cut and
#: flagged `truncated`, so output size stays bounded on a bulk deletion.
MAX_REMOVED_LINES_PER_HUNK = 40

#: Longest list of call sites reported per changed symbol. More hits than this
#: are cut and flagged `truncated`, so a common name cannot flood the output.
MAX_CALL_SITES_PER_SYMBOL = 20

#: Wall-clock limit for any single git call.
GIT_TIMEOUT_SECONDS = 60

#: Width a tab counts for when comparing indentation.
TAB_WIDTH = 4

#: Octal file mode git records for a submodule.
SUBMODULE_MODE = "160000"

#: `git grep` exits 1 when nothing matches; that is an answer, not a failure.
GREP_OK_CODES = (0, 1)

EXIT_OK = 0
EXIT_ERROR = 2

_DIFF_ARGS = (
    "-c",
    "diff.relative=false",
    "-c",
    "core.quotePath=false",
    "diff",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--full-index",
    "--src-prefix=a/",
    "--dst-prefix=b/",
    "-U0",
)

_GREP_ARGS = (
    "-c",
    "grep.column=false",
    "-c",
    "grep.fullName=false",
    "grep",
    "--no-color",
    "-n",
    "-w",
    "-F",
    "-I",
    "-z",
)
_MODE_HEADERS = ("new file mode ", "deleted file mode ", "old mode ", "new mode ")
_DEV_NULL = "/dev/null"
_SOURCE_PREFIX = "a/"
_TARGET_PREFIX = "b/"
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_ABSENT_BLOB_RE = re.compile(r"^0+$")

_IDENT = r"[A-Za-z_$][\w$]*"

#: One pattern per definition form; group 1 is the name. Applied to every
#: file regardless of extension.
_DEFINITION_RES = (
    re.compile(rf"^\s*(?:async\s+)?def\s+({_IDENT})\s*\("),
    re.compile(rf"^\s*class\s+({_IDENT})\b"),
    re.compile(
        rf"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*({_IDENT})\s*\("
    ),
    re.compile(
        rf"^\s*(?:export\s+)?(?:(?:const|let|var)\s+)?({_IDENT})\s*=\s*(?:async\s+)?function\b"
    ),
    re.compile(
        rf"^\s*(?:export\s+)?(?:(?:const|let|var)\s+)?({_IDENT})\s*=\s*(?:async\s+)?"
        rf"(?:\(.*\)|{_IDENT})(?:\s*:\s*[^=]+?)?\s*=>"
    ),
    re.compile(
        rf"^\s*(?:(?:static|async|public|private|protected|get|set)\s+)*({_IDENT})\s*"
        rf"\((?:[^()]|\([^()]*\))*\)\s*(?::\s*[^{{;]+)?\{{\s*$"
    ),
)

#: Words the method pattern would otherwise read as a method name.
_NON_DEFINITION_KEYWORDS = frozenset(
    {"if", "for", "while", "switch", "catch", "with", "function", "return"}
)


class GitError(Exception):
    """A git command failed; the message is git's own error text."""


@dataclass
class Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    removed: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)


@dataclass
class FileChange:
    old_path: str = ""
    new_path: str = ""
    old_blob: str = ""
    new_blob: str = ""
    is_submodule: bool = False
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def path(self) -> str:
        """Where the file lives now; the old path for a deleted file."""
        return self.new_path or self.old_path


def _run(cwd: str | None, args: list[str]) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(f"git {args[-1]}: {exc}") from exc


def run_git(cwd: str | None, args: list[str], ok_codes: tuple[int, ...] = (0,)) -> str:
    """Run git with an argv list and return stdout.

    Raise GitError when git exits with a code outside `ok_codes`, cannot start,
    or runs past the timeout.
    """
    proc = _run(cwd, args)
    if proc.returncode not in ok_codes:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(detail or f"git exited {proc.returncode}")
    return proc.stdout.decode("utf-8", errors="replace")


def definition_name(line: str) -> str | None:
    """Name defined on `line`, or None when the line is not a definition."""
    for pattern in _DEFINITION_RES:
        match = pattern.match(line)
        if match and match.group(1) not in _NON_DEFINITION_KEYWORDS:
            return match.group(1)
    return None


def _indent(line: str) -> int:
    expanded = line.expandtabs(TAB_WIDTH)
    return len(expanded) - len(expanded.lstrip(" "))


def enclosing_function(
    file_lines: list[str], start_index: int, changed: list[str]
) -> str | None:
    """Name of the function that holds a hunk, or None when none is nameable.

    `changed` is the hunk's lines on the side being searched; `start_index` is
    the 0-based index in `file_lines` where they begin.
    """
    anchor = next((line for line in changed if line.strip()), None)
    if anchor is None:
        return None
    own_name = definition_name(anchor)
    if own_name:
        return own_name
    threshold = _indent(anchor)
    if threshold == 0:
        return None
    for line in reversed(file_lines[:start_index]):
        if not line.strip() or line.lstrip().startswith(")"):
            continue
        line_indent = _indent(line)
        if line_indent >= threshold:
            continue
        name = definition_name(line)
        if name:
            return name
        if line_indent == 0:
            return None
        threshold = line_indent
    return None


def _count(text: str | None) -> int:
    return 1 if text is None else int(text)


def _clean_name(raw: str, prefix: str) -> str:
    name = raw.rstrip("\t")
    if name == _DEV_NULL:
        return ""
    return name.removeprefix(prefix)


def _read_hunk(lines: list[str], start: int, header: re.Match[str]) -> tuple[Hunk, int]:
    """Read the hunk whose header is at `lines[start]`; return it and the next index."""
    hunk = Hunk(
        old_start=int(header.group(1)),
        old_count=_count(header.group(2)),
        new_start=int(header.group(3)),
        new_count=_count(header.group(4)),
    )
    remaining_old, remaining_new = hunk.old_count, hunk.new_count
    index = start + 1
    while index < len(lines) and (remaining_old > 0 or remaining_new > 0):
        line = lines[index]
        if line.startswith("-"):
            hunk.removed.append(line[1:])
            remaining_old -= 1
        elif line.startswith("+"):
            hunk.added.append(line[1:])
            remaining_new -= 1
        elif not line.startswith("\\"):
            break
        index += 1
    while index < len(lines) and lines[index].startswith("\\"):
        index += 1
    return hunk, index


def _apply_header_line(change: FileChange, line: str) -> None:
    if line.startswith("index "):
        blobs, _, mode = line[len("index ") :].partition(" ")
        change.old_blob, _, change.new_blob = blobs.partition("..")
        change.is_submodule |= mode == SUBMODULE_MODE
    elif line.startswith(_MODE_HEADERS):
        change.is_submodule |= line.split(" ")[-1] == SUBMODULE_MODE
    elif line.startswith("--- "):
        change.old_path = _clean_name(line[4:], _SOURCE_PREFIX)
    elif line.startswith("+++ "):
        change.new_path = _clean_name(line[4:], _TARGET_PREFIX)


def parse_diff(diff_text: str) -> list[FileChange]:
    """Parse a `-U0` unified diff into the files that carry text hunks.

    Binary files, pure renames, and mode-only changes have no hunks and are
    dropped here, as are submodule changes.
    """
    lines = diff_text.split("\n")
    changes: list[FileChange] = []
    current: FileChange | None = None
    index = 0
    while index < len(lines):
        line = lines[index]
        header = _HUNK_RE.match(line)
        if line.startswith("diff --git "):
            current = FileChange()
            changes.append(current)
            index += 1
        elif current is not None and header:
            hunk, index = _read_hunk(lines, index, header)
            current.hunks.append(hunk)
        else:
            if current is not None:
                _apply_header_line(current, line)
            index += 1
    return [c for c in changes if c.hunks and not c.is_submodule]


def _read_old_side(root: str, change: FileChange) -> list[str]:
    if not change.old_blob or _ABSENT_BLOB_RE.match(change.old_blob):
        return []
    return run_git(root, ["cat-file", "-p", change.old_blob]).split("\n")


def _is_present_blob(root: str, blob: str) -> bool:
    """True when `blob` names an object the repository holds."""
    if not blob or _ABSENT_BLOB_RE.match(blob):
        return False
    return _run(root, ["cat-file", "-e", blob]).returncode == 0


def _read_new_side(root: str, change: FileChange) -> list[str]:
    if _is_present_blob(root, change.new_blob):
        return run_git(root, ["cat-file", "-p", change.new_blob]).split("\n")
    try:
        with open(
            f"{root}/{change.path}", encoding="utf-8", errors="replace"
        ) as handle:
            return handle.read().split("\n")
    except OSError:
        return []


def _bounds(start: int, count: int) -> tuple[int | None, int | None]:
    """First and last line of a hunk side; None for a side with no lines."""
    if count == 0:
        return None, None
    return start, start + count - 1


def _capped(lines: list[str]) -> tuple[list[str], bool]:
    return lines[:MAX_REMOVED_LINES_PER_HUNK], len(lines) > MAX_REMOVED_LINES_PER_HUNK


def _removed_entry(change: FileChange, hunk: Hunk, function: str) -> dict:
    start, end = _bounds(hunk.old_start, hunk.old_count)
    lines, truncated = _capped(hunk.removed)
    return {
        "file": change.path,
        "oldStart": start,
        "oldEnd": end,
        "function": function,
        "lines": lines,
        "truncated": truncated,
    }


def _unclassified_entry(change: FileChange, hunk: Hunk) -> dict:
    old_start, old_end = _bounds(hunk.old_start, hunk.old_count)
    new_start, new_end = _bounds(hunk.new_start, hunk.new_count)
    changed = [f"-{line}" for line in hunk.removed] + [
        f"+{line}" for line in hunk.added
    ]
    lines, truncated = _capped(changed)
    return {
        "file": change.path,
        "oldStart": old_start,
        "oldEnd": old_end,
        "newStart": new_start,
        "newEnd": new_end,
        "lines": lines,
        "truncated": truncated,
    }


def _hunk_symbols(hunk: Hunk, old_name: str | None, new_name: str | None) -> set[str]:
    """Symbols a hunk changed: its enclosing functions and names it (re)defines."""
    defined = (definition_name(line) for line in [*hunk.removed, *hunk.added])
    return {name for name in (old_name, new_name, *defined) if name}


def _classify_file(
    root: str, change: FileChange, removed: list[dict], unclassified: list[dict]
) -> set[str]:
    """File one change's hunks under `removed` or `unclassified`; return its symbols."""
    old_lines = (
        _read_old_side(root, change) if any(h.removed for h in change.hunks) else []
    )
    new_lines = (
        _read_new_side(root, change) if any(h.added for h in change.hunks) else []
    )
    symbols: set[str] = set()
    for hunk in change.hunks:
        old_name = (
            enclosing_function(old_lines, hunk.old_start - 1, hunk.removed)
            if hunk.removed
            else None
        )
        new_name = (
            enclosing_function(new_lines, hunk.new_start - 1, hunk.added)
            if hunk.added
            else None
        )
        symbols |= _hunk_symbols(hunk, old_name, new_name)
        function = old_name if hunk.removed else new_name
        if function is None:
            unclassified.append(_unclassified_entry(change, hunk))
        elif hunk.removed:
            removed.append(_removed_entry(change, hunk, function))
    return symbols


def _added_line_positions(change: FileChange) -> set[tuple[str, int]]:
    """`(file, line)` of every line the change added, in working-tree numbering."""
    return {
        (change.path, hunk.new_start + offset)
        for hunk in change.hunks
        for offset in range(hunk.new_count)
    }


def _grep_revision(base: str) -> str | None:
    """Right-hand revision of a range `base`; None when `base` is not a range."""
    if ".." not in base:
        return None
    return base.rpartition("..")[2] or "HEAD"


def _callers_entry(
    root: str,
    symbol: str,
    added_lines: set[tuple[str, int]],
    revision: str | None,
) -> dict:
    """Call sites of `symbol`, outside the diff's own lines.

    Searches the working tree, or `revision` when one is given.
    """
    prefix = f"{revision}:" if revision else ""
    output = run_git(
        root,
        [*_GREP_ARGS, "-e", symbol, *([revision] if revision else []), "--"],
        ok_codes=GREP_OK_CODES,
    )
    sites: list[dict] = []
    for record in output.split("\n"):
        fields = record.split("\0", 2)
        if len(fields) != 3:
            continue
        path, line_text, text = fields
        path = path.removeprefix(prefix)
        line = int(line_text)
        if (path, line) in added_lines or definition_name(text) == symbol:
            continue
        sites.append({"file": path, "line": line, "text": text})
    return {
        "symbol": symbol,
        "sites": sites[:MAX_CALL_SITES_PER_SYMBOL],
        "truncated": len(sites) > MAX_CALL_SITES_PER_SYMBOL,
    }


def collect_focus(root: str, base: str) -> dict:
    """Build the focus list for the working tree against `base`."""
    diff_text = run_git(root, [*_DIFF_ARGS, base, "--"])
    removed: list[dict] = []
    unclassified: list[dict] = []
    symbols: set[str] = set()
    added_lines: set[tuple[str, int]] = set()
    for change in parse_diff(diff_text):
        symbols |= _classify_file(root, change, removed, unclassified)
        added_lines |= _added_line_positions(change)
    revision = _grep_revision(base)
    callers = [
        _callers_entry(root, symbol, added_lines, revision)
        for symbol in sorted(symbols)
    ]
    return {"removed": removed, "callers": callers, "unclassified": unclassified}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--base",
        required=True,
        help=(
            "Revision passed to git diff: HEAD or a branch (diff against the "
            "working tree), or a range such as main...HEAD (diff of committed "
            "changes)."
        ),
    )
    args = parser.parse_args(argv)
    if args.base.startswith("-"):
        parser.error("--base must be a revision, not an option")

    try:
        root = run_git(None, ["rev-parse", "--show-toplevel"]).strip()
        result = collect_focus(root, args.base)
    except GitError as exc:
        print(f"change_focus: {exc}", file=sys.stderr)
        return EXIT_ERROR

    print(json.dumps(result, sort_keys=True))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
