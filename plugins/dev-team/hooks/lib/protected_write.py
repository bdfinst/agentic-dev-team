"""protected_write — which tool calls write to a protected file.

The shared matcher behind the write guards: `boundary_events_write_guard.py`
for the boundary-events ledger, `pr_gate_write_guard.py` for the PR review
gate file and the round ledger. A guard builds one `ProtectedPath` from the
file's name and asks it two questions:

- `targets_path(file_path, cwd, locations)`: does a Write/Edit-style
  `file_path` name the protected file?
- `bash_may_write(command)`: may a Bash command text write to it?

The Bash check is an allowlist of exact forms, not a model of the shell. A
lexical guard cannot follow bash (a redefined program, an expansion, a changed
`PATH`, zsh syntax), so a command that does not name the file is allowed
unread, and one that does is allowed only when all of it is one of these
forms. The command is first normalized: a backslash before a newline joins the
lines, whole-line `#` comments are dropped, and outer blanks are stripped.

- **A read.** One simple command: `cat`, `head`, `tail`, `wc`, `ls`, `stat`,
  `grep`, `rg`, `file`, `sha256sum`, `shasum`, `md5` or `jq`, with options and
  arguments made only of plain characters or quoted text. No unquoted shell
  metacharacter appears, no `$` or backtick inside double quotes, and `rg`
  gets no option that runs a program (`--pre`).
- **A delete.** `rm` or `rm -f` and literal paths, when the `ProtectedPath`
  allows deleting the file.
- **A sanctioned writer call.** `python3 <script> <args>`, where the script is
  a `"$CLAUDE_PLUGIN_ROOT/..."` or absolute path that resolves to one of the
  file's sanctioned scripts, and the arguments are literal words or
  double-quoted variables. An optional first line `RUN_ID=$(...)` may compute
  the run id with `hooks/lib/review_run_id.py`, named in either way.

Everything else that names the file blocks: a pipeline, `&&`, `cd`, a
redirect, a here-document, an environment prefix, a function, `cp` and `mv`.
A name that never appears literally (a glob, a name assembled at run time) is
not matched. This is a lexical guard, not a sandbox: it raises the cost of a
direct write.

File-tool paths are compared by realpath, so a symlink to the file and a
case-variant path on a case-insensitive filesystem match too.

Stdlib-only. See ADR 0014.
"""

from __future__ import annotations

import os
import re
import string
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

import artifact_paths

#: A command that names the file and is longer than this many characters
#: blocks without parsing.
MAX_COMMAND_CHARS = 64 * 1024

_PATH_FIELDS = ("file_path", "path", "notebook_path")
_BLANKS = " \t"
#: Programs a read may run. `less` and `more` are not here (either can run a
#: shell command), and neither is `diff`, `test` or `find`.
_READ_PROGRAMS = frozenset(
    {
        "cat",
        "head",
        "tail",
        "wc",
        "ls",
        "stat",
        "grep",
        "rg",
        "file",
        "sha256sum",
        "shasum",
        "md5",
        "jq",
    }
)
#: The only characters an unquoted word may hold. A `=` is also allowed in a
#: `--option=value` word.
_PLAIN_CHARACTERS = frozenset(string.ascii_letters + string.digits + "_./,:@%+-")
_PYTHON = re.compile(r"python(\d+(\.\d+)*)?")
_PLUGIN_ROOT_VARIABLE = re.compile(
    r"\$\{CLAUDE_PLUGIN_ROOT\}|\$CLAUDE_PLUGIN_ROOT(?![A-Za-z0-9_])"
)
_VARIABLE = re.compile(r"\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*\})")
_RUN_ID_ASSIGNMENT = re.compile(r"RUN_ID=\$\((.*)\)", re.DOTALL)
_RUN_ID_OF_BRANCH_DIFF = re.compile(r'python3 "(?P<script>[^"]+)" --branch-diff')
_RUN_ID_OF_FILES = re.compile(
    r"printf '%s\\n' (?P<files>.+) \| python3 \"(?P<script>[^\"]+)\"", re.DOTALL
)
_RUN_ID_SCRIPT = Path(__file__).resolve().parent / "review_run_id.py"
_RUN_ID_SCRIPT_VARIABLE_FORMS = (
    "$CLAUDE_PLUGIN_ROOT/hooks/lib/review_run_id.py",
    "${CLAUDE_PLUGIN_ROOT}/hooks/lib/review_run_id.py",
)
_CASE_INSENSITIVE_PLATFORMS = ("darwin", "win32")

Locations = Callable[[str], Iterable[Path]]


def write_target_path(tool_input: object) -> str:
    """The path a Write/Edit/MultiEdit/NotebookEdit call targets (the first of
    `file_path`, `path`, `notebook_path` that is a non-empty string), or an
    empty string."""
    if not isinstance(tool_input, dict):
        return ""
    for field in _PATH_FIELDS:
        value = tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def artifact_locations(subdir: str, name: str, cwd: str) -> list[Path]:
    """Where a write to `.claude/<subdir>/<name>` lands: the file under the
    repo root, and the pre-migration legacy path `<project-root>/<subdir>/<name>`.

    `artifact_paths.resolve_file` moves an untracked file at the legacy path
    into place the next time anything reads or emits, whenever the new-location
    file does not yet exist. Guarding only the new location would let a write
    plant a forged file at the legacy path that a later, legitimate read then
    promotes."""
    resolved = artifact_paths.resolve_file(
        subdir, name, Path(cwd) if cwd else Path.cwd(), migrate=False
    )
    return [resolved, artifact_paths.project_root(start=cwd) / subdir / name]


def _canonical_path(path: str) -> str:
    """`path` resolved through symlinks, and casefolded on a platform whose
    filesystem ignores case."""
    resolved = os.path.realpath(path)
    return (
        resolved.casefold() if sys.platform in _CASE_INSENSITIVE_PLATFORMS else resolved
    )


def _nearest_directory(path: str) -> str:
    """The closest directory above `path` that exists."""
    directory = os.path.dirname(path)
    while not os.path.isdir(directory) and os.path.dirname(directory) != directory:
        directory = os.path.dirname(directory)
    return directory


def _statements(command: str) -> list[str] | None:
    """`command` as its statements: the text of each non-empty line, outer
    blanks stripped, whole-line comments dropped, and a backslash before a
    newline joining the lines. A newline inside quotes stays in its statement.

    None for text this guard cannot read: a backslash anywhere else, or an
    unterminated quote. One pass, linear in the command's length."""
    statements: list[str] = []
    line: list[str] = []
    at_line_start = True
    size = len(command)
    i = 0

    def end_line() -> None:
        text = "".join(line).strip(_BLANKS)
        if text:
            statements.append(text)
        line.clear()

    while i < size:
        char = command[i]
        if char == "\n":
            end_line()
            at_line_start = True
            i += 1
        elif char in _BLANKS:
            line.append(char)
            i += 1
        elif char == "#" and at_line_start:
            newline = command.find("\n", i)
            i = size if newline < 0 else newline
        elif char == "\\":
            if not command.startswith("\n", i + 1):
                return None
            at_line_start = False
            i += 2
        elif char in "'\"":
            end = command.find(char, i + 1)
            if end < 0 or (char == '"' and "\\" in command[i:end]):
                return None
            line.append(command[i : end + 1])
            at_line_start = False
            i = end + 1
        else:
            line.append(char)
            at_line_start = False
            i += 1
    end_line()
    return statements


def _words(statement: str, *, expand_plugin_root: bool = False) -> list[str] | None:
    """`statement` split into words with their quotes removed, or None when
    any part of it is more than plain text: an unquoted character outside
    `_PLAIN_CHARACTERS`, or a `$` or backtick inside double quotes.

    With `expand_plugin_root`, a double-quoted `$VAR` is allowed and
    `$CLAUDE_PLUGIN_ROOT` is replaced by the hook's own value (None when
    unset), so the word reads as the shell will see it. Any other `$VAR` stays
    in the word as written, so a caller can refuse a word that holds one."""
    words: list[str] = []
    word: list[str] = []
    in_word = False
    i = 0
    size = len(statement)
    while i < size:
        char = statement[i]
        if char in _BLANKS:
            if in_word:
                words.append("".join(word))
            word.clear()
            in_word = False
            i += 1
            continue
        in_word = True
        if char in "'\"":
            end = statement.find(char, i + 1)
            if end < 0:
                return None
            body = statement[i + 1 : end]
            if char == '"':
                body_words = _double_quoted(body, expand_plugin_root)
                if body_words is None:
                    return None
                body = body_words
            word.append(body)
            i = end + 1
        elif char in _PLAIN_CHARACTERS or (
            char == "=" and "".join(word[:2]).startswith("--")
        ):
            word.append(char)
            i += 1
        else:
            return None
    if in_word:
        words.append("".join(word))
    return words


def _double_quoted(body: str, expand_plugin_root: bool) -> str | None:
    """The text of a double-quoted `body`, or None when it holds a backtick or a
    `$` this guard will not follow. With `expand_plugin_root`, a plain `$VAR`
    other than the plugin root is kept as written."""
    if "`" in body:
        return None
    if not expand_plugin_root:
        return None if "$" in body else body
    root = os.environ.get("CLAUDE_PLUGIN_ROOT", "")
    if _PLUGIN_ROOT_VARIABLE.search(body):
        if not root:
            return None
        body = _PLUGIN_ROOT_VARIABLE.sub(lambda _match: root, body)
    return None if "$" in _VARIABLE.sub("", body) else body


def _runs_a_program(option: str) -> bool:
    """True for an `rg` option that names a program to run: `--pre`,
    `--pre-glob`, `--hostname-bin`, with or without `=value`."""
    return option == "--pre" or option.startswith(
        ("--pre=", "--pre-glob", "--hostname-bin")
    )


def _is_plain_read(words: list[str]) -> bool:
    if not words or words[0] not in _READ_PROGRAMS:
        return False
    return not (words[0] == "rg" and any(_runs_a_program(word) for word in words))


def _is_run_id_script(path: str) -> bool:
    """True when `path` is `review_run_id.py`, named through the plugin-root
    variable or by absolute path: Claude Code writes the absolute path in place
    of `${CLAUDE_PLUGIN_ROOT}` when it loads a skill."""
    if path in _RUN_ID_SCRIPT_VARIABLE_FORMS:
        return True
    if not os.path.isabs(path) or "$" in path or "`" in path:
        return False
    return _canonical_path(path) == _canonical_path(str(_RUN_ID_SCRIPT))


def _is_run_id_assignment(statement: str) -> bool:
    """True for `RUN_ID=$(...)` where the body is one of the two ways
    `/dev-team:code-review` computes a review run id."""
    assignment = _RUN_ID_ASSIGNMENT.fullmatch(statement)
    if assignment is None:
        return False
    body = assignment.group(1)
    of_branch_diff = _RUN_ID_OF_BRANCH_DIFF.fullmatch(body)
    if of_branch_diff is not None:
        return _is_run_id_script(of_branch_diff["script"])
    of_files = _RUN_ID_OF_FILES.fullmatch(body)
    return (
        of_files is not None
        and _is_run_id_script(of_files["script"])
        and _words(of_files["files"]) is not None
    )


class ProtectedPath:
    """A file that only its own writer may write.

    `name_regex` matches the file's name, with any boundary the caller needs
    (for example a lookahead that keeps `<name>.bak` out); it is matched
    case-insensitively. `allow_delete` lets `rm` through: only writes that
    change what the file holds count. `sanctioned_scripts` are the absolute
    paths of the scripts that write the file by design; a `python3` call of one
    is allowed.
    """

    def __init__(
        self,
        name_regex: str,
        *,
        allow_delete: bool = False,
        sanctioned_scripts: tuple[str | Path, ...] = (),
    ) -> None:
        self._name = re.compile(name_regex, re.IGNORECASE)
        self._allow_delete = allow_delete
        self._sanctioned_scripts = frozenset(
            _canonical_path(str(path)) for path in sanctioned_scripts
        )

    def targets_path(self, file_path: str, cwd: str, locations: Locations) -> bool:
        """True when `file_path` (`~` expanded, joined against `cwd` if not
        absolute) resolves to one of the paths `locations` returns for `cwd` or
        for the target's own directory, so another worktree's file matches too.

        Both sides are compared by realpath, and casefolded on macOS and
        Windows. `locations` runs only after the file name matches, so the git
        calls behind a repo-root lookup are skipped for the many Write/Edit
        calls that plainly name another file. The name is matched on the path
        as written and on its resolution, so a symlink with another name is
        caught.
        """
        if not file_path:
            return False
        candidate = os.path.expanduser(file_path)
        if not os.path.isabs(candidate):
            anchor = os.path.realpath(cwd) if cwd else os.getcwd()
            candidate = os.path.join(anchor, candidate)
        resolved = os.path.realpath(candidate)

        if not any(
            self._name.fullmatch(os.path.basename(path))
            for path in (os.path.normpath(candidate), resolved)
        ):
            return False
        wanted = _canonical_path(resolved)
        return any(
            _canonical_path(str(location)) == wanted
            for start in (cwd, _nearest_directory(resolved))
            for location in locations(start)
        )

    def bash_may_write(self, command: str) -> bool:
        """True when `command` may write the file: it names the file and is not
        one of the allowed forms (see the module docstring).

        A command that never names the file returns before any parsing. One
        that does and is over `MAX_COMMAND_CHARS` blocks."""
        if not command or not self._name.search(command):
            return False
        if len(command) > MAX_COMMAND_CHARS:
            return True
        statements = _statements(command)
        return statements is None or not self._allowed(statements)

    def _allowed(self, statements: list[str]) -> bool:
        if not statements:
            return True
        if len(statements) == 2:
            return _is_run_id_assignment(statements[0]) and self._is_writer_call(
                statements[1]
            )
        if len(statements) != 1:
            return False
        words = _words(statements[0])
        if words is not None and (_is_plain_read(words) or self._is_delete(words)):
            return True
        return self._is_writer_call(statements[0])

    def _is_delete(self, words: list[str]) -> bool:
        """True for `rm [-f] <path>...` when deleting is allowed."""
        if not self._allow_delete or words[:1] != ["rm"]:
            return False
        paths = words[2:] if words[1:2] == ["-f"] else words[1:]
        return bool(paths) and not any(path.startswith("-") for path in paths)

    def _is_writer_call(self, statement: str) -> bool:
        """True for `python3 <script> <args>` where the script, as the shell
        will resolve it, is one of the sanctioned writers."""
        words = _words(statement, expand_plugin_root=True)
        if words is None or len(words) < 2 or not _PYTHON.fullmatch(words[0]):
            return False
        script = words[1]
        return (
            os.path.isabs(script)
            and "$" not in script
            and _canonical_path(script) in self._sanctioned_scripts
        )
