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
  each `git grep -w` hit for the symbol as `{file, line, text}`, in git's
  order, except hits on lines the diff added and single-line definitions of
  the symbol itself (a definition whose parameter list spans several lines is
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
hunks. Old-side content comes from the diff's `index <old>..<new>` blob id.
New-side content comes from the `<new>` blob when git has it (a committed
change), and from the working-tree file otherwise (an uncommitted change).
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
block), so a block under `if __name__ == "__main__":` or a top-level object
literal never borrows the function above it. A line that closes a multi-line
parameter list (it starts with `)`, or is a destructuring closer such as
`}) {` or `}: Props) {`) does not lower the threshold. Python (`def`,
`async def`, `class`) and JavaScript/TypeScript definitions are recognised:
`function name(`, `function* name(`, `name = (...) =>`, `name = function`, and
methods `name(...) {`, each with optional modifiers (`export`, `default`,
`static`, `async`, `get`, `set`, `public`, `private`, `protected`,
`readonly`). A method or arrow field whose parameter list continues on later
lines (`async load(`, `handle = (`) counts when a line at the same indent
later closes it with `) {` or `) =>`. No match means the hunk is
unclassified.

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

#: A line that closes a multi-line parameter list: it starts with `)`, or is a
#: destructuring closer such as `}) {`, `}: Props) {`, `]) {`.
_SIGNATURE_CLOSER_RE = re.compile(r"^\s*(?:\)|[}\]][^(){}\[\]]*\)[^()]*\{\s*$)")

#: Words the method pattern would otherwise read as a method name.
_NON_DEFINITION_KEYWORDS = frozenset(
    {"if", "for", "while", "switch", "catch", "with", "function", "return"}
)


class GitError(Exception):
    """A git command failed; the message names the command and git's error."""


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


def _subcommand(args: list[str]) -> str:
    """The git subcommand in `args`, skipping leading `-c key=value` pairs."""
    index = 0
    while args[index] == "-c":
        index += 2
    return args[index]


def _stdout_or_raise(
    proc: subprocess.CompletedProcess[bytes],
    subcommand: str,
    ok_codes: tuple[int, ...] = (0,),
) -> str:
    if proc.returncode not in ok_codes:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(f"git {subcommand}: {detail or f'exited {proc.returncode}'}")
    return proc.stdout.decode("utf-8", errors="replace")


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
        raise GitError(f"git {_subcommand(args)}: {exc}") from exc


def run_git(cwd: str | None, args: list[str], ok_codes: tuple[int, ...] = (0,)) -> str:
    """Run git with an argv list and return stdout.

    Raise GitError when git exits with a code outside `ok_codes`, cannot start,
    or runs past the timeout.
    """
    return _stdout_or_raise(_run(cwd, args), _subcommand(args), ok_codes)


def _read_diff(root: str, base: str) -> str:
    try:
        proc = run_safe_git_diff(
            _DIFF_FLAGS,
            cwd=root,
            target=base,
            timeout=GIT_TIMEOUT_SECONDS,
            pathspec=(_WHOLE_TREE_PATHSPEC,),
            config=_DIFF_CONFIG,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(f"git diff: {exc}") from exc
    return _stdout_or_raise(proc, "diff")


def _indent(line: str) -> int:
    expanded = line.expandtabs(TAB_WIDTH)
    return len(expanded) - len(expanded.lstrip(" "))


def _following(file_lines: list[str], index: int) -> list[str]:
    """The bounded window of lines starting at `index`."""
    return file_lines[index : index + SIGNATURE_LOOKAHEAD_LINES]


def _closes_signature(following: list[str], opener_indent: int) -> bool:
    """True when the next line at the opener's indent closes its parameter list
    and opens a block (`) {` or `) =>`)."""
    for line in following:
        if not line.strip():
            continue
        line_indent = _indent(line)
        if line_indent < opener_indent:
            return False
        if line_indent == opener_indent:
            text = line.strip()
            return text.startswith(")") and (text.endswith("{") or "=>" in text)
    return False


def definition_name(line: str, following: list[str] | None = None) -> str | None:
    """Name defined on `line`, or None when the line is not a definition.

    `following` is the window of lines after `line`. A method or arrow field
    whose parameter list continues on later lines is a definition only when
    `following` shows the closer; without it those forms are not recognised.
    """
    for pattern in _DEFINITION_RES:
        match = pattern.match(line)
        if match and match.group(1) not in _NON_DEFINITION_KEYWORDS:
            return match.group(1)
    if following is None:
        return None
    for pattern in _OPENER_RES:
        match = pattern.match(line)
        if (
            match
            and match.group(1) not in _NON_DEFINITION_KEYWORDS
            and _closes_signature(following, _indent(line))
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
        anchor, _following(file_lines, start_index + anchor_offset + 1)
    )
    if own_name:
        return own_name
    threshold = _indent(anchor)
    if threshold == 0:
        return None
    for index in range(start_index - 1, -1, -1):
        line = file_lines[index]
        if not line.strip() or _SIGNATURE_CLOSER_RE.match(line):
            continue
        line_indent = _indent(line)
        if line_indent >= threshold:
            continue
        name = definition_name(line, _following(file_lines, index + 1))
        if name:
            return name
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
        if line.startswith(_REMOVED_MARKER):
            hunk.removed.append(line.removeprefix(_REMOVED_MARKER))
            remaining_old -= 1
        elif line.startswith(_ADDED_MARKER):
            hunk.added.append(line.removeprefix(_ADDED_MARKER))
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


def _read_old_side(root: str, change: FileChange) -> list[str]:
    if not change.old_blob or _ABSENT_BLOB_RE.match(change.old_blob):
        return []
    return run_git(root, ["cat-file", "-p", change.old_blob]).split("\n")


def _read_new_side(root: str, change: FileChange) -> list[str]:
    if change.new_blob:
        proc = _run(root, ["cat-file", "-p", change.new_blob])
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", errors="replace").split("\n")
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


def _cut(text: str) -> str:
    return text[:MAX_LINE_CHARS]


def _capped(lines: list[str]) -> tuple[list[str], bool]:
    kept = lines[:MAX_REMOVED_LINES_PER_HUNK]
    return [_cut(line) for line in kept], len(lines) > MAX_REMOVED_LINES_PER_HUNK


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
    changed = [f"{_REMOVED_MARKER}{line}" for line in hunk.removed] + [
        f"{_ADDED_MARKER}{line}" for line in hunk.added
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
    """`(file, line)` of every line the change added, in new-side numbering."""
    return {
        (change.path, hunk.new_start + offset)
        for hunk in change.hunks
        for offset in range(hunk.new_count)
    }


def _grep_revision(base: str) -> str | None:
    """Right-hand revision of a range `base`; None when `base` is not a range."""
    if ".." not in base:
        return None
    revision = base.rpartition("..")[2] or "HEAD"
    if revision.startswith("-"):
        raise GitError(f"git grep: revision must not start with '-': {revision}")
    return revision


def _whole_word_re(symbol: str) -> re.Pattern[str]:
    """Match `symbol` as git's `-w` does: not inside a longer word."""
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(symbol)}(?![A-Za-z0-9_])")


def _find_callers(
    root: str,
    symbols: list[str],
    added_lines: set[tuple[str, int]],
    revision: str | None,
) -> list[dict]:
    """Call sites for every symbol from one `git grep`, outside the diff's lines.

    Searches the working tree, or `revision` when one is given. Each hit goes
    to every symbol it names as a whole word; a symbol stops collecting at one
    site past `MAX_CALL_SITES_PER_SYMBOL`.
    """
    if not symbols:
        return []
    patterns = [arg for symbol in symbols for arg in ("-e", symbol)]
    output = run_git(
        root,
        [*_GREP_ARGS, *patterns, *([revision] if revision else []), "--"],
        ok_codes=GREP_OK_CODES,
    )
    prefix = f"{revision}:" if revision else ""
    word_res = {symbol: _whole_word_re(symbol) for symbol in symbols}
    hits: dict[str, list[dict]] = {symbol: [] for symbol in symbols}
    collecting = set(symbols)
    for record in output.split("\n"):
        fields = record.split(_GREP_FIELD_SEPARATOR, _GREP_FIELD_COUNT - 1)
        if len(fields) != _GREP_FIELD_COUNT:
            continue
        path, line_text, text = fields
        path = path.removeprefix(prefix)
        line = int(line_text)
        if (path, line) in added_lines:
            continue
        defined = definition_name(text)
        for symbol in sorted(collecting):
            if defined != symbol and word_res[symbol].search(text):
                hits[symbol].append({"file": path, "line": line, "text": _cut(text)})
                if len(hits[symbol]) > MAX_CALL_SITES_PER_SYMBOL:
                    collecting.discard(symbol)
        if not collecting:
            break
    return [
        {
            "symbol": symbol,
            "sites": hits[symbol][:MAX_CALL_SITES_PER_SYMBOL],
            "truncated": len(hits[symbol]) > MAX_CALL_SITES_PER_SYMBOL,
        }
        for symbol in symbols
    ]


def collect_focus(root: str, base: str) -> dict:
    """Build the focus list for the working tree against `base`."""
    diff_text = _read_diff(root, base)
    removed: list[dict] = []
    unclassified: list[dict] = []
    symbols: set[str] = set()
    added_lines: set[tuple[str, int]] = set()
    for change in parse_diff(diff_text):
        symbols |= _classify_file(root, change, removed, unclassified)
        added_lines |= _added_line_positions(change)
    ordered = sorted(symbols)
    callers = _find_callers(
        root, ordered[:MAX_SYMBOLS], added_lines, _grep_revision(base)
    )
    return {
        "removed": removed,
        "callers": callers,
        "symbolsTruncated": len(ordered) > MAX_SYMBOLS,
        "unclassified": unclassified,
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
