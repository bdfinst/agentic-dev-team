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
  side for additions) and every name a changed line defines on a single line.
  `sites` is each `git grep -w` hit for the symbol as `{file, line, text}`, in
  git's order, except hits on lines the diff added and single-line definitions
  of the symbol itself (this includes Python `def foo(` and a JavaScript
  method or arrow field with its whole parameter list on one line; a
  JavaScript method or arrow field whose parameter list spans several lines is
  listed as a site). `sites` is capped at `MAX_CALL_SITES_PER_SYMBOL`;
  `truncated` is true only when more hits than that remain. A symbol nobody
  calls has empty `sites`. At most `MAX_SYMBOLS` symbols are searched, in
  sorted order.
- `symbolsTruncated`: true when changed symbols beyond `MAX_SYMBOLS` were
  dropped from `callers`, false otherwise.
- `unclassified`: `[{file, oldStart, oldEnd, newStart, newEnd, lines,
  truncated}]` for each hunk with no nameable function. `lines` holds the
  hunk's changed lines with a `-` or `+` prefix, same cap as `removed`. A side
  with no lines (a pure addition has no old side) reports `null` for both of
  its bounds.

Every emitted hunk line and site `text` longer than `MAX_LINE_CHARS`
characters is cut to that length; shorter text is emitted untrimmed. The cut
keeps a minified file from flooding the output.

A hunk with only added lines inside a function is in neither `removed` nor
`unclassified`: it has a function, and nothing was removed.

## Which content is read

`--base` goes to `git diff` through the shared safe wrapper
(`hooks/lib/git_safe_diff.py`) with `-U0 --inter-hunk-context=0
--find-renames` and fixed prefixes, so user git config cannot reshape the
hunks. Old-side content comes from the diff's `index <old>..<new>` blob id;
new-side content comes from the `<new>` blob when git has it (a committed
change). All blobs are read through one `git cat-file --batch` process. When
the new blob is missing (an uncommitted change), the working-tree file is
read instead, unless it is a symlink or resolves outside the repository.
Call sites are searched in the working tree, except when `--base` is a range
(`A..B` or `A...B`): then they are searched in the right-hand revision (`HEAD`
when it is empty), so line numbers match the diff even when the working tree
has moved on.

## How the enclosing function is found

The old side of the file is searched for a hunk that removed lines; the new
side is searched for any hunk that added lines (which also feeds `callers`
for a hunk that did both). If the hunk's first non-blank line is itself a
definition, that definition is the answer. Otherwise the search walks
backward from the hunk to the nearest definition line indented strictly less
than that first line. Passing any other line indented less than the current
threshold lowers the threshold to that indent (the hunk sits inside that
block), and reaching indent 0 ends the search with no function, so a block
under `if __name__ == "__main__":` or a top-level object literal never
borrows the function above it. A line that closes a multi-line parameter list
(it starts with `)`, or is a destructuring closer such as `}) {`,
`}: Props) {` or `} = {}) {`, or continues a pattern, as `}: {` does) does
not lower the threshold. Python (`def`, `async def`,
`class`) and JavaScript/TypeScript definitions are recognised:
`function name(`, `function* name(`, `name = (...) =>`, `name = function`, and
methods `name(...) {`, each with optional modifiers (`export`, `default`,
`static`, `async`, `get`, `set`, `public`, `private`, `protected`,
`readonly`). A method or arrow field whose parameter list continues on later
lines (`async load(`, `handle = (`, `load({`) counts when a line at the same
indent closes it with `) {`, `) =>`, or a destructuring closer (`}) {`,
`}: Props) => {`, `]) {`, `} = {}) {`, or `}) => {` after an inline type
opened by `}: {`); a chained call such as `).then((r) => {` is not such a
closer. No match means the hunk is unclassified.

Binary files and submodule changes are skipped. Any git failure writes the
error to stderr, leaves stdout empty, and exits 2; so does a `--base` value
that starts with `-`.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.append(str(_HOOKS_LIB_DIR))

from git_safe_diff import run_safe_git_diff  # type: ignore[import-not-found]

#: Longest run of lines reported per hunk. A hunk that deletes more is cut and
#: flagged `truncated`, so output size stays bounded on a bulk deletion.
MAX_REMOVED_LINES_PER_HUNK = 40

#: Longest list of call sites reported per changed symbol. More hits than this
#: are cut and flagged `truncated`, so a common name cannot flood the output.
MAX_CALL_SITES_PER_SYMBOL = 20

#: Most changed symbols searched for call sites. Symbols beyond it (in sorted
#: order) are dropped and `symbolsTruncated` is set, so one search stays small.
MAX_SYMBOLS = 50

#: Longest emitted hunk line or call-site text. Longer text is cut, not
#: trimmed, so a minified file cannot flood the output.
MAX_LINE_CHARS = 400

#: Wall-clock limit for any single git call.
GIT_TIMEOUT_SECONDS = 60

#: Width a tab counts for when comparing indentation.
TAB_WIDTH = 4

#: Lines after a parameter-list opener searched for its closer.
SIGNATURE_LOOKAHEAD_LINES = 60

#: Line count of a hunk side whose header omits it.
DEFAULT_HUNK_LINE_COUNT = 1

#: Revision a range such as `main..` ends at when its right side is empty.
DEFAULT_RANGE_END = "HEAD"

#: Octal file mode git records for a submodule.
SUBMODULE_MODE = "160000"

#: `git grep` exits 1 when nothing matches; that is an answer, not a failure.
GREP_OK_CODES = (0, 1)

EXIT_OK = 0
EXIT_ERROR = 2

_SOURCE_PREFIX = "a/"
_TARGET_PREFIX = "b/"
_DIFF_CONFIG = ("core.quotePath=false",)
_DIFF_FLAGS = (
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--full-index",
    f"--src-prefix={_SOURCE_PREFIX}",
    f"--dst-prefix={_TARGET_PREFIX}",
    "-U0",
    "--inter-hunk-context=0",
    "--find-renames",
)
#: Matches every path; its `--` keeps a base that names a file from being read
#: as a path.
_WHOLE_TREE_PATHSPEC = ":/"

#: A leading `-c key=value` pair in a git argv.
_CONFIG_FLAG = "-c"
_CONFIG_FLAG_WIDTH = 2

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
#: `git grep -n -z` record: path, line number, matched text.
_GREP_FIELD_SEPARATOR = "\0"
_GREP_FIELD_COUNT = 3

_DIFF_HEADER_MARKER = "diff --git "
_INDEX_MARKER = "index "
_OLD_FILE_MARKER = "--- "
_NEW_FILE_MARKER = "+++ "
_REMOVED_MARKER = "-"
_ADDED_MARKER = "+"
_NO_NEWLINE_MARKER = "\\"
_MODE_HEADERS = ("new file mode ", "deleted file mode ", "old mode ", "new mode ")
_DEV_NULL = "/dev/null"
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_ABSENT_BLOB_RE = re.compile(r"^0+$")

_IDENT = r"[A-Za-z_$][\w$]*"
_MODIFIERS = (
    r"(?:(?:export|default|static|async|get|set|public|private|protected|readonly)\s+)*"
)
_DECLARATOR = r"(?:(?:const|let|var)\s+)?"
_UNCLOSED_PARENS = r"\((?:[^()]|\([^()]*\))*$"

#: One pattern per single-line definition form; group 1 is the name. Applied
#: to every file regardless of extension.
_DEFINITION_RES = (
    re.compile(rf"^\s*(?:async\s+)?def\s+({_IDENT})\s*\("),
    re.compile(rf"^\s*class\s+({_IDENT})\b"),
    re.compile(
        rf"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\b\s*\*?\s*({_IDENT})\s*\("
    ),
    re.compile(
        rf"^\s*{_MODIFIERS}{_DECLARATOR}({_IDENT})\s*=\s*(?:async\s+)?function\b"
    ),
    re.compile(
        rf"^\s*{_MODIFIERS}{_DECLARATOR}({_IDENT})\s*=\s*(?:async\s+)?"
        rf"(?:\(.*\)|{_IDENT})(?:\s*:\s*[^=]+?)?\s*=>"
    ),
    re.compile(
        rf"^\s*{_MODIFIERS}({_IDENT})\s*"
        rf"\((?:[^()]|\([^()]*\))*\)\s*(?::\s*[^{{;]+)?\{{\s*$"
    ),
)

#: Method and arrow-field openers whose parameter list continues on later
#: lines. They count only when `_closes_signature` finds the closer.
_OPENER_RES = (
    re.compile(rf"^\s*{_MODIFIERS}({_IDENT})\s*{_UNCLOSED_PARENS}"),
    re.compile(
        rf"^\s*{_MODIFIERS}{_DECLARATOR}({_IDENT})\s*=\s*(?:async\s+)?{_UNCLOSED_PARENS}"
    ),
)

#: What may follow the `)` that closes a parameter list and opens the body:
#: an optional return type, then `{` or `=>`. A chained call such as
#: `).then((r) => {` does not match.
_BODY_OPENING_RE = re.compile(r"\s*(?::[^{=]+)?\s*(?:\{|=>)")

#: A destructuring pattern continued by a type or default value that opens a
#: new bracket on the closer line: `}: {`, `} = {`, `]: [`.
_PATTERN_CONTINUATION_RE = re.compile(r"^[}\]]\s*[:=].*[{\[]$")

#: Words the method pattern would otherwise read as a method name.
_NON_DEFINITION_KEYWORDS = frozenset(
    {"if", "for", "while", "switch", "catch", "with", "function", "return"}
)

#: Decoded blob lines by blob id; None when git does not hold the object.
Blobs = dict[str, "list[str] | None"]


class GitError(Exception):
    """A git command failed; the message names the command and git's error."""


@dataclass
class Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    removed_lines: list[str] = field(default_factory=list)
    added_lines: list[str] = field(default_factory=list)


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


@dataclass
class FileFocus:
    """What one changed file contributes to the focus list."""

    removed_entries: list[dict] = field(default_factory=list)
    unclassified_entries: list[dict] = field(default_factory=list)
    symbols: set[str] = field(default_factory=set)


def _looks_like_option(value: str) -> bool:
    return value.startswith("-")


def _subcommand(args: list[str]) -> str:
    """The git subcommand in `args`, skipping leading `-c key=value` pairs."""
    index = 0
    while args[index] == _CONFIG_FLAG:
        index += _CONFIG_FLAG_WIDTH
    return args[index]


def _checked_stdout(
    proc: subprocess.CompletedProcess[bytes],
    subcommand: str,
    ok_codes: tuple[int, ...] = (0,),
) -> bytes:
    if proc.returncode not in ok_codes:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(f"git {subcommand}: {detail or f'exited {proc.returncode}'}")
    return proc.stdout


def _run(
    cwd: str | None, args: list[str], stdin: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            input=stdin,
            capture_output=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(f"git {_subcommand(args)}: {exc}") from exc


def run_git(cwd: str | None, args: list[str], ok_codes: tuple[int, ...] = (0,)) -> str:
    """Run git with an argv list and return stdout.

    Raise GitError when git exits with a code outside `ok_codes`, cannot start,
    or runs past the timeout.
    """
    output = _checked_stdout(_run(cwd, args), _subcommand(args), ok_codes)
    return output.decode("utf-8", errors="replace")


def _read_diff(root: str, base: str) -> str:
    try:
        proc = run_safe_git_diff(
            _DIFF_FLAGS,
            cwd=root,
            target=base,
            timeout=GIT_TIMEOUT_SECONDS,
            pathspec=(_WHOLE_TREE_PATHSPEC,),
            config_overrides=_DIFF_CONFIG,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(f"git diff: {exc}") from exc
    return _checked_stdout(proc, "diff").decode("utf-8", errors="replace")


def _indent_width(line: str) -> int:
    expanded = line.expandtabs(TAB_WIDTH)
    return len(expanded) - len(expanded.lstrip(" "))


def _lookahead_window(file_lines: list[str], index: int) -> list[str]:
    """The bounded window of lines starting at `index`."""
    return file_lines[index : index + SIGNATURE_LOOKAHEAD_LINES]


def _first_unmatched_close(text: str) -> int:
    """Index of the first `)` with no `(` before it in `text`; -1 when none."""
    depth = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            if depth == 0:
                return index
            depth -= 1
    return -1


def _closer_verdict(text: str) -> bool | None:
    """Classify a stripped line at an opener's indent.

    True: it closes the parameter list and opens the body, i.e. its first
    unmatched `)` is followed by an optional type and then `{` or `=>`
    (`) {`, `}) {`, `} = getDefaults()) {`, `}: Props) => {`). None: it
    continues a destructuring pattern (`}: {`, `} = {`) and the closer is
    further on. False: anything else, such as `}, async () => {`, whose
    parentheses are all matched.
    """
    if not text.startswith((")", "}", "]")):
        return False
    close = _first_unmatched_close(text)
    if close != -1:
        return _BODY_OPENING_RE.match(text, close + 1) is not None
    return None if _PATTERN_CONTINUATION_RE.match(text) else False


def _closes_signature(lookahead: list[str], opener_indent: int) -> bool:
    """True when a later line at the opener's indent closes its parameter list
    and opens the body; lines indented deeper, and pattern continuations such
    as `}: {`, are passed over."""
    for line in lookahead:
        if not line.strip():
            continue
        line_indent = _indent_width(line)
        if line_indent < opener_indent:
            return False
        if line_indent == opener_indent:
            verdict = _closer_verdict(line.strip())
            if verdict is not None:
                return verdict
    return False


def _is_signature_closer(line: str) -> bool:
    """True for a line the backward scan passes without lowering its threshold:
    one starting with `)`, a closer of a destructured parameter list, or a
    pattern continuation such as `}: {`."""
    text = line.strip()
    return text.startswith(")") or _closer_verdict(text) is not False


def definition_name(line: str, lookahead: list[str] | None = None) -> str | None:
    """Name defined on `line`, or None when the line is not a definition.

    `lookahead` is the window of lines after `line`. A method or arrow field
    whose parameter list continues on later lines is a definition only when
    `lookahead` shows the closer; without it those forms are not recognised.
    """
    for pattern in _DEFINITION_RES:
        match = pattern.match(line)
        if match and match.group(1) not in _NON_DEFINITION_KEYWORDS:
            return match.group(1)
    if lookahead is None:
        return None
    for pattern in _OPENER_RES:
        match = pattern.match(line)
        if (
            match
            and match.group(1) not in _NON_DEFINITION_KEYWORDS
            and _closes_signature(lookahead, _indent_width(line))
        ):
            return match.group(1)
    return None


def enclosing_function(
    file_lines: list[str], start_index: int, changed: list[str]
) -> str | None:
    """Name of the function that holds a hunk, or None when none is nameable.

    `changed` is the hunk's lines on the side being searched; `start_index` is
    the 0-based index in `file_lines` where they begin.
    """
    anchor_offset = next(
        (offset for offset, line in enumerate(changed) if line.strip()), None
    )
    if anchor_offset is None:
        return None
    anchor = changed[anchor_offset]
    own_name = definition_name(
        anchor, _lookahead_window(file_lines, start_index + anchor_offset + 1)
    )
    if own_name:
        return own_name
    threshold = _indent_width(anchor)
    if threshold == 0:
        return None
    for index in range(start_index - 1, -1, -1):
        line = file_lines[index]
        if not line.strip() or _is_signature_closer(line):
            continue
        line_indent = _indent_width(line)
        if line_indent >= threshold:
            continue
        name = definition_name(line, _lookahead_window(file_lines, index + 1))
        if name:
            return name
        if line_indent == 0:
            return None
        threshold = line_indent
    return None


def _parse_hunk_count(text: str | None) -> int:
    return DEFAULT_HUNK_LINE_COUNT if text is None else int(text)


def _clean_name(raw: str, prefix: str) -> str:
    name = raw.rstrip("\t")
    if name == _DEV_NULL:
        return ""
    return name.removeprefix(prefix)


def _read_hunk(lines: list[str], start: int, header: re.Match[str]) -> tuple[Hunk, int]:
    """Read the hunk whose header is at `lines[start]`; return it and the next index."""
    hunk = Hunk(
        old_start=int(header.group(1)),
        old_count=_parse_hunk_count(header.group(2)),
        new_start=int(header.group(3)),
        new_count=_parse_hunk_count(header.group(4)),
    )
    remaining_old, remaining_new = hunk.old_count, hunk.new_count
    index = start + 1
    while index < len(lines) and (remaining_old > 0 or remaining_new > 0):
        line = lines[index]
        if line.startswith(_REMOVED_MARKER):
            hunk.removed_lines.append(line.removeprefix(_REMOVED_MARKER))
            remaining_old -= 1
        elif line.startswith(_ADDED_MARKER):
            hunk.added_lines.append(line.removeprefix(_ADDED_MARKER))
            remaining_new -= 1
        elif not line.startswith(_NO_NEWLINE_MARKER):
            break
        index += 1
    while index < len(lines) and lines[index].startswith(_NO_NEWLINE_MARKER):
        index += 1
    return hunk, index


def _apply_header_line(change: FileChange, line: str) -> None:
    if line.startswith(_INDEX_MARKER):
        blobs, _, mode = line.removeprefix(_INDEX_MARKER).partition(" ")
        change.old_blob, _, change.new_blob = blobs.partition("..")
        change.is_submodule |= mode == SUBMODULE_MODE
    elif line.startswith(_MODE_HEADERS):
        change.is_submodule |= line.split(" ")[-1] == SUBMODULE_MODE
    elif line.startswith(_OLD_FILE_MARKER):
        change.old_path = _clean_name(
            line.removeprefix(_OLD_FILE_MARKER), _SOURCE_PREFIX
        )
    elif line.startswith(_NEW_FILE_MARKER):
        change.new_path = _clean_name(
            line.removeprefix(_NEW_FILE_MARKER), _TARGET_PREFIX
        )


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
        if line.startswith(_DIFF_HEADER_MARKER):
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


def _is_real_blob(blob_id: str) -> bool:
    return bool(blob_id) and not _ABSENT_BLOB_RE.match(blob_id)


def _wanted_blob_ids(changes: list[FileChange]) -> list[str]:
    """Blob ids the classification reads: old side for removals, new for additions."""
    wanted: list[str] = []
    for change in changes:
        if any(hunk.removed_lines for hunk in change.hunks):
            wanted.append(change.old_blob)
        if any(hunk.added_lines for hunk in change.hunks):
            wanted.append(change.new_blob)
    return [blob_id for blob_id in wanted if _is_real_blob(blob_id)]


def _release_blobs(
    blobs: Blobs, pending_reads: Counter[str], change: FileChange
) -> None:
    """Drop each blob `change` consumed once no later file needs it."""
    for blob_id in _wanted_blob_ids([change]):
        pending_reads[blob_id] -= 1
        if pending_reads[blob_id] == 0:
            blobs.pop(blob_id, None)


def _parse_batch_output(output: bytes, requested: list[str]) -> Blobs:
    """Parse `git cat-file --batch` output for `requested`, in request order."""
    blobs: Blobs = {}
    position = 0
    for blob_id in requested:
        header_end = output.index(b"\n", position)
        header = output[position:header_end].split(b" ")
        position = header_end + 1
        if len(header) == 2:
            blobs[blob_id] = None
            continue
        size = int(header[2])
        content = output[position : position + size]
        position += size + 1
        blobs[blob_id] = content.decode("utf-8", errors="replace").split("\n")
    return blobs


def _read_blobs(root: str, blob_ids: list[str]) -> Blobs:
    """Read every blob through one `git cat-file --batch` process."""
    unique = list(dict.fromkeys(blob_ids))
    if not unique:
        return {}
    proc = _run(root, ["cat-file", "--batch"], stdin="\n".join(unique).encode() + b"\n")
    output = _checked_stdout(proc, "cat-file")
    try:
        return _parse_batch_output(output, unique)
    except (ValueError, IndexError) as exc:
        raise GitError("git cat-file: unexpected --batch output") from exc


def _old_side_lines(change: FileChange, blobs: Blobs) -> list[str]:
    if not _is_real_blob(change.old_blob):
        return []
    lines = blobs.get(change.old_blob)
    if lines is None:
        raise GitError(f"git cat-file: object {change.old_blob} is missing")
    return lines


def _read_working_tree(root: str, relative_path: str) -> list[str]:
    """Lines of a working-tree file; empty for a symlink or a path outside root."""
    path = Path(root) / relative_path
    if path.is_symlink():
        return []
    try:
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(Path(root).resolve()):
            return []
        return resolved.read_text(encoding="utf-8", errors="replace").split("\n")
    except (OSError, RuntimeError):
        return []


def _read_new_side(root: str, change: FileChange, blobs: Blobs) -> list[str]:
    lines = blobs.get(change.new_blob)
    if lines is not None:
        return lines
    return _read_working_tree(root, change.path)


def _side_bounds(start: int, count: int) -> tuple[int | None, int | None]:
    """First and last line of a hunk side; None for a side with no lines."""
    if count == 0:
        return None, None
    return start, start + count - 1


def _cut(text: str) -> str:
    return text[:MAX_LINE_CHARS]


def _capped(lines: list[str]) -> tuple[list[str], bool]:
    kept = lines[:MAX_REMOVED_LINES_PER_HUNK]
    return [_cut(line) for line in kept], len(lines) > MAX_REMOVED_LINES_PER_HUNK


def _removed_entry(change: FileChange, hunk: Hunk, function: str) -> dict:
    start, end = _side_bounds(hunk.old_start, hunk.old_count)
    lines, truncated = _capped(hunk.removed_lines)
    return {
        "file": change.path,
        "oldStart": start,
        "oldEnd": end,
        "function": function,
        "lines": lines,
        "truncated": truncated,
    }


def _unclassified_entry(change: FileChange, hunk: Hunk) -> dict:
    old_start, old_end = _side_bounds(hunk.old_start, hunk.old_count)
    new_start, new_end = _side_bounds(hunk.new_start, hunk.new_count)
    changed = [f"{_REMOVED_MARKER}{line}" for line in hunk.removed_lines] + [
        f"{_ADDED_MARKER}{line}" for line in hunk.added_lines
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


def _hunk_symbols(
    hunk: Hunk, old_side_function: str | None, new_side_function: str | None
) -> set[str]:
    """Symbols a hunk changed: its enclosing functions and names it (re)defines."""
    defined = (
        definition_name(line) for line in [*hunk.removed_lines, *hunk.added_lines]
    )
    names = (old_side_function, new_side_function, *defined)
    return {name for name in names if name}


def _classify_file(root: str, change: FileChange, blobs: Blobs) -> FileFocus:
    """File one change's hunks under `removed` or `unclassified`; collect symbols."""
    has_removals = any(hunk.removed_lines for hunk in change.hunks)
    has_additions = any(hunk.added_lines for hunk in change.hunks)
    old_lines = _old_side_lines(change, blobs) if has_removals else []
    new_lines = _read_new_side(root, change, blobs) if has_additions else []
    focus = FileFocus()
    for hunk in change.hunks:
        old_side_function = (
            enclosing_function(old_lines, hunk.old_start - 1, hunk.removed_lines)
            if hunk.removed_lines
            else None
        )
        new_side_function = (
            enclosing_function(new_lines, hunk.new_start - 1, hunk.added_lines)
            if hunk.added_lines
            else None
        )
        focus.symbols |= _hunk_symbols(hunk, old_side_function, new_side_function)
        function = old_side_function if hunk.removed_lines else new_side_function
        if function is None:
            focus.unclassified_entries.append(_unclassified_entry(change, hunk))
        elif hunk.removed_lines:
            focus.removed_entries.append(_removed_entry(change, hunk, function))
    return focus


def _added_positions(change: FileChange) -> set[tuple[str, int]]:
    """`(file, line number)` of every line the change added, in new-side numbering."""
    return {
        (change.path, hunk.new_start + offset)
        for hunk in change.hunks
        for offset in range(hunk.new_count)
    }


def _grep_revision(base: str) -> str | None:
    """Right-hand revision of a range `base`; None when `base` is not a range."""
    if ".." not in base:
        return None
    revision = base.rpartition("..")[2] or DEFAULT_RANGE_END
    if _looks_like_option(revision):
        raise GitError(f"git grep: revision must not start with '-': {revision}")
    return revision


def _whole_word_re(symbol: str) -> re.Pattern[str]:
    """Match `symbol` as git's `-w` does: not inside a longer word."""
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(symbol)}(?![A-Za-z0-9_])")


def _parse_grep_records(output: str, prefix: str) -> Iterator[tuple[str, int, str]]:
    """Yield `(path, line number, text)` for each `git grep -n -z` record."""
    for record in output.split("\n"):
        fields = record.split(_GREP_FIELD_SEPARATOR, _GREP_FIELD_COUNT - 1)
        if len(fields) == _GREP_FIELD_COUNT:
            path, line_text, text = fields
            yield path.removeprefix(prefix), int(line_text), text


def _collect_sites(
    records: Iterator[tuple[str, int, str]],
    symbols: list[str],
    added_positions: set[tuple[str, int]],
) -> dict[str, list[dict]]:
    """Attribute each hit to the symbols it names as whole words.

    A symbol stops collecting at one site past `MAX_CALL_SITES_PER_SYMBOL`.
    """
    word_res = {symbol: _whole_word_re(symbol) for symbol in symbols}
    sites: dict[str, list[dict]] = {symbol: [] for symbol in symbols}
    collecting = list(symbols)
    for path, line_number, text in records:
        if (path, line_number) in added_positions:
            continue
        defined = definition_name(text)
        for symbol in collecting:
            if defined != symbol and word_res[symbol].search(text):
                site = {"file": path, "line": line_number, "text": _cut(text)}
                sites[symbol].append(site)
        collecting = [
            s for s in collecting if len(sites[s]) <= MAX_CALL_SITES_PER_SYMBOL
        ]
        if not collecting:
            break
    return sites


def _find_callers(
    root: str,
    symbols: list[str],
    added_positions: set[tuple[str, int]],
    revision: str | None,
) -> list[dict]:
    """Call sites for every symbol from one `git grep`, outside the diff's lines.

    Searches the working tree, or `revision` when one is given.
    """
    if not symbols:
        return []
    patterns = [arg for symbol in symbols for arg in ("-e", symbol)]
    output = run_git(
        root,
        [*_GREP_ARGS, *patterns, *([revision] if revision else []), "--"],
        ok_codes=GREP_OK_CODES,
    )
    records = _parse_grep_records(output, f"{revision}:" if revision else "")
    sites = _collect_sites(records, symbols, added_positions)
    return [
        {
            "symbol": symbol,
            "sites": sites[symbol][:MAX_CALL_SITES_PER_SYMBOL],
            "truncated": len(sites[symbol]) > MAX_CALL_SITES_PER_SYMBOL,
        }
        for symbol in symbols
    ]


def collect_focus(root: str, base: str) -> dict:
    """Build the focus list for the working tree against `base`."""
    changes = parse_diff(_read_diff(root, base))
    wanted = _wanted_blob_ids(changes)
    blobs = _read_blobs(root, wanted)
    pending_reads = Counter(wanted)
    removed_entries: list[dict] = []
    unclassified_entries: list[dict] = []
    symbols: set[str] = set()
    added_positions: set[tuple[str, int]] = set()
    for change in changes:
        focus = _classify_file(root, change, blobs)
        removed_entries.extend(focus.removed_entries)
        unclassified_entries.extend(focus.unclassified_entries)
        symbols |= focus.symbols
        added_positions |= _added_positions(change)
        _release_blobs(blobs, pending_reads, change)
    ordered = sorted(symbols)
    callers = _find_callers(
        root, ordered[:MAX_SYMBOLS], added_positions, _grep_revision(base)
    )
    return {
        "removed": removed_entries,
        "callers": callers,
        "symbolsTruncated": len(ordered) > MAX_SYMBOLS,
        "unclassified": unclassified_entries,
    }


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
    if _looks_like_option(args.base):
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
