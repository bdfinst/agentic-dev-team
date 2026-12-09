"""protected_write — which tool calls write to a protected file.

The shared matcher behind the write guards: `boundary_events_write_guard.py`
for the boundary-events ledger, `pr_gate_write_guard.py` for the PR review
gate file and the round ledger. A guard builds one `ProtectedPath` from the
file's name and asks it two questions:

- `targets_path(file_path, cwd, locations)`: does a Write/Edit-style
  `file_path` name the protected file?
- `bash_writes(command, cwd, locations)`: may a Bash command text write to it?

The Bash check denies by default. It splits the command into statements at
every unquoted `;`, `&`, `|` and newline, and reads each token with its quotes
removed. A command that names the file is allowed only when every statement
that names it is one of:

- a read-only program (`cat`, `grep`, `ls`, `git log`, ...) with no output
  redirect aimed at the file and no option that runs a program or writes a
  file (`rg --pre`, `git grep -O`, `find -fprint`);
- `rm`, when the `ProtectedPath` allows deleting the file;
- a `cp` or `mv` whose operands that name the file are all sources that
  resolve to the protected location itself (`mv` counts as a delete);
- `python <script>`, where the script resolves to one of the file's
  sanctioned writer scripts and no `-c`, `-m` or `-` runs other code.

Every other statement that names the file blocks, whatever its shape: a
write by an interpreter or shell, `ln`, `install`, `rsync`, a variable
assignment, a here-document, unbalanced quotes, or a path built by `$(...)`
all fall to the default. A name that never appears literally (a glob, a name
assembled at run time) is not matched. This is a lexical guard, not a
sandbox: it raises the cost of a direct write.

The tokenizer is hand-written rather than `shlex`: `shlex` drops the quotes,
so a quoted `';'` argument would look like a statement separator and split a
write away from the program that makes it.

File-tool paths are compared by realpath, so a symlink to the file and a
case-variant path on a case-insensitive filesystem match too.

Stdlib-only. See ADR 0014.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

import artifact_paths

#: A command that names the file and is longer than this many characters
#: blocks without parsing.
MAX_COMMAND_CHARS = 64 * 1024

_PATH_FIELDS = ("file_path", "path", "notebook_path")
_STATEMENT_SEPARATORS = ";&|\n"
_BLANKS = " \t\r"
_ESCAPABLE_IN_DOUBLE_QUOTES = '$`"\\'
_SUBSTITUTIONS = ("$(", "`", "<(", ">(")
#: Programs that only read what they are given. `less` and `more` are not
#: here: either can run a shell command.
_READ_ONLY_PROGRAMS = frozenset(
    {
        "cat",
        "head",
        "tail",
        "grep",
        "ls",
        "stat",
        "test",
        "[",
        "wc",
        "file",
        "diff",
        "cmp",
        "sha256sum",
        "shasum",
        "md5",
        "md5sum",
    }
)
#: `git` subcommands that only read.
_READ_ONLY_GIT_SUBCOMMANDS = frozenset(
    {
        "log",
        "status",
        "diff",
        "show",
        "grep",
        "check-ignore",
        "ls-files",
        "rev-parse",
        "blame",
    }
)
#: `git` options that name a program to run or a file to write.
_GIT_DENIED_OPTION_PREFIXES = (
    "-O",
    "-c",
    "--open-files-in-pager",
    "--output",
    "--ext-diff",
    "--textconv",
    "--config-env",
)
#: `rg` options that name a program to run.
_RG_DENIED_OPTION_PREFIXES = ("--pre", "--hostname-bin")
#: `find` primaries that run a command or write a file.
_FIND_DENIED_PRIMARIES = frozenset(
    {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fls"}
)
_PYTHON = re.compile(r"python(\d+(\.\d+)*)?")
#: `python` options that take no value and run no code.
_PYTHON_SAFE_OPTIONS = re.compile(r"-[BEIOSbdqsuv]+")
_PLUGIN_ROOT_VARIABLE = re.compile(
    r"\$\{CLAUDE_PLUGIN_ROOT\}|\$CLAUDE_PLUGIN_ROOT(?![A-Za-z0-9_])"
)
_PLUGIN_ROOT_ASSIGNMENT = re.compile(r"(?<![\w$])CLAUDE_PLUGIN_ROOT(?:=|$)")
_UNRESOLVABLE = frozenset("$`*?[{")
_DIRECTORY_CHANGERS = frozenset({"cd", "pushd", "popd"})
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


class _Statement(NamedTuple):
    tokens: list[str]
    #: (token index, offset in that token) of the first unquoted `>`, or None.
    redirect_at: tuple[int, int] | None


def _statements(command: str) -> list[_Statement]:
    """`command` split into statements of unquoted tokens.

    Raises ValueError for an unterminated quote. A `#` that starts a word
    begins a comment, and a backslash before a newline continues the line.
    One pass: every step is linear in the command's length."""
    statements: list[_Statement] = []
    tokens: list[str] = []
    word: list[str] = []
    in_word = False
    redirect_at: tuple[int, int] | None = None
    size = len(command)
    i = 0

    def end_word() -> None:
        nonlocal in_word
        if in_word:
            tokens.append("".join(word))
        word.clear()
        in_word = False

    def end_statement() -> None:
        nonlocal redirect_at
        end_word()
        if tokens:
            statements.append(_Statement(list(tokens), redirect_at))
        tokens.clear()
        redirect_at = None

    while i < size:
        char = command[i]
        i += 1
        if char in _STATEMENT_SEPARATORS:
            end_statement()
        elif char in _BLANKS:
            end_word()
        elif char == "#" and not in_word:
            newline = command.find("\n", i)
            i = size if newline < 0 else newline
        elif char == "\\":
            if command.startswith("\n", i):
                i += 1
            elif command.startswith("\r\n", i):
                i += 2
            elif i < size:
                word.append(command[i])
                in_word = True
                i += 1
        elif char == "'":
            end = command.find("'", i)
            if end < 0:
                raise ValueError("unterminated single quote")
            word.append(command[i:end])
            in_word = True
            i = end + 1
        elif char == '"':
            in_word = True
            i = _read_double_quoted(command, i, word)
        else:
            if char == ">" and redirect_at is None:
                redirect_at = (len(tokens), len(word))
            word.append(char)
            in_word = True
    end_statement()
    return statements


def _read_double_quoted(command: str, start: int, word: list[str]) -> int:
    """Append the double-quoted text that begins at `start` to `word` and
    return the index after the closing quote."""
    i = start
    size = len(command)
    while i < size:
        char = command[i]
        if char == '"':
            return i + 1
        if char == "\\" and i + 1 < size:
            following = command[i + 1]
            if following == "\n":
                i += 2
                continue
            if following in _ESCAPABLE_IN_DOUBLE_QUOTES:
                word.append(following)
                i += 2
                continue
        word.append(char)
        i += 1
    raise ValueError("unterminated double quote")


def _is_option(token: str) -> bool:
    return token.startswith("-") and token != "-"


def _is_long_option(token: str, option: str) -> bool:
    """True when `token` is `option` or an abbreviation of it that `getopt`
    accepts (`--target-dir` for `--target-directory`)."""
    name = token.split("=", 1)[0]
    return len(name) >= 3 and option.startswith(name)


def _splits_options(args: list[str]) -> tuple[list[str], list[str]]:
    """`args` as (options, operands); everything after `--` is an operand."""
    options: list[str] = []
    operands: list[str] = []
    for index, arg in enumerate(args):
        if arg == "--":
            operands.extend(args[index + 1 :])
            break
        (options if _is_option(arg) else operands).append(arg)
    return options, operands


def _copies_to_somewhere_else_or_links(option: str) -> bool:
    """True for a `cp`/`mv` option that makes the last operand not the
    destination (`-t`, `--target-directory`) or that links rather than copies
    (`-l`, `-s`, `--link`, `--symbolic-link`), so the operands no longer read
    as sources."""
    if option.startswith("--"):
        return any(
            _is_long_option(option, long)
            for long in ("--target-directory", "--link", "--symbolic-link")
        )
    return any(letter in option[1:] for letter in "tls")


class _Call(NamedTuple):
    """What a statement needs to know about the command it sits in."""

    cwd: str
    locations: Locations | None
    #: False once the command changes directory, so a relative path no longer
    #: resolves against `cwd`.
    cwd_is_reliable: bool
    #: True when the command assigns `CLAUDE_PLUGIN_ROOT` itself.
    resets_plugin_root: bool


class ProtectedPath:
    """A file that only its own writer may write.

    `name_regex` matches the file's name, with any boundary the caller needs
    (for example a lookahead that keeps `<name>.bak` out); it is matched
    case-insensitively. `allow_delete` lets `rm`, and a `mv` that moves the
    file away, through: only writes that change what the file holds count.
    `sanctioned_scripts` are the absolute paths of the scripts that write the
    file by design; a `python` invocation of one is allowed.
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
        self._sanctioned_scripts = tuple(str(path) for path in sanctioned_scripts)

    def targets_path(self, file_path: str, cwd: str, locations: Locations) -> bool:
        """True when `file_path` (`~` expanded, joined against `cwd` if not
        absolute) resolves to one of the paths `locations(cwd)` returns.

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
            _canonical_path(str(location)) == wanted for location in locations(cwd)
        )

    def bash_writes(
        self, command: str, cwd: str = "", locations: Locations | None = None
    ) -> bool:
        """True when `command` may write the file: it names the file and a
        statement naming it is not one of the allowed forms (see the module
        docstring).

        `cwd` and `locations` (as for `targets_path`) let a `cp` or `mv`
        operand be resolved; without `locations` such an operand blocks.

        A command that never names the file returns before any parsing. One
        that does and is over `MAX_COMMAND_CHARS` blocks, and so does one with
        a here-document. Tokenizing is a single pass, so every step is linear
        in the command's length.
        """
        if not command or not self._name.search(command):
            return False
        if len(command) > MAX_COMMAND_CHARS or "<<" in command:
            return True
        try:
            statements = _statements(command)
        except ValueError:
            return True
        call = _Call(
            cwd,
            locations,
            cwd_is_reliable=not any(
                statement.tokens[0].lstrip("({") in _DIRECTORY_CHANGERS
                for statement in statements
            ),
            resets_plugin_root=any(
                _PLUGIN_ROOT_ASSIGNMENT.search(token)
                for statement in statements
                for token in statement.tokens
            ),
        )
        return any(
            not self._statement_allowed(statement, call)
            for statement in statements
            if any(self._name.search(token) for token in statement.tokens)
        )

    def _statement_allowed(self, statement: _Statement, call: _Call) -> bool:
        tokens = statement.tokens
        if any(marker in token for token in tokens for marker in _SUBSTITUTIONS):
            return False
        if self._redirects_into_file(statement):
            return False
        program, args = tokens[0], tokens[1:]
        if program in _READ_ONLY_PROGRAMS:
            return True
        if program == "rg":
            return not any(arg.startswith(_RG_DENIED_OPTION_PREFIXES) for arg in args)
        if program == "find":
            return not any(
                arg in _FIND_DENIED_PRIMARIES or arg.startswith("-fprint")
                for arg in args
            )
        if program == "git":
            return self._git_reads_only(args)
        if program == "rm":
            return self._allow_delete
        if program in ("cp", "mv"):
            return (
                program == "cp" or self._allow_delete
            ) and self._copies_the_file_out(args, call)
        if _PYTHON.fullmatch(program):
            return self._runs_sanctioned_script(args, call)
        return False

    def _redirects_into_file(self, statement: _Statement) -> bool:
        """True when the file's name follows an unquoted output redirect
        (`>`, `>>`, `>|`, `>&`, `&>`): any `>` ahead of the name counts."""
        if statement.redirect_at is None:
            return False
        index, offset = statement.redirect_at
        tokens = statement.tokens
        return self._name.search(tokens[index], offset) is not None or any(
            self._name.search(token) for token in tokens[index + 1 :]
        )

    @staticmethod
    def _git_reads_only(args: list[str]) -> bool:
        subcommand = next((arg for arg in args if not _is_option(arg)), "")
        return subcommand in _READ_ONLY_GIT_SUBCOMMANDS and not any(
            arg.startswith(_GIT_DENIED_OPTION_PREFIXES) for arg in args
        )

    def _copies_the_file_out(self, args: list[str], call: _Call) -> bool:
        """True when every `cp`/`mv` operand that names the file is a source
        that resolves to the protected location itself, so the file is read or
        moved away and never written. An operand that cannot be resolved
        reliably, or that names the file anywhere else, is not allowed."""
        if not call.cwd_is_reliable or call.locations is None:
            return False
        options, operands = _splits_options(args)
        if any(_copies_to_somewhere_else_or_links(option) for option in options):
            return False
        named = [
            index
            for index, operand in enumerate(operands)
            if self._name.search(operand)
        ]
        if not named or len(operands) < 2 or len(operands) - 1 in named:
            return False
        protected = {
            _canonical_path(str(location)) for location in call.locations(call.cwd)
        }
        return all(_resolve(operands[index], call) in protected for index in named)

    def _runs_sanctioned_script(self, args: list[str], call: _Call) -> bool:
        """True for `python [-BEIOSbdqsuv] <script> ...` where the script is
        one of the sanctioned writers, resolved the way the shell will."""
        script = ""
        for arg in args:
            if _is_option(arg):
                if not _PYTHON_SAFE_OPTIONS.fullmatch(arg):
                    return False
                continue
            script = arg
            break
        if not script or call.resets_plugin_root:
            return False
        resolved = _resolve(script, call)
        return resolved is not None and resolved in {
            _canonical_path(path) for path in self._sanctioned_scripts
        }


def _resolve(operand: str, call: _Call) -> str | None:
    """`operand` as the shell will resolve it, as a canonical path, or None
    when it cannot be known: an unset or unexpandable variable, a glob, a
    command substitution, or a relative path after a `cd`.

    `$CLAUDE_PLUGIN_ROOT` expands from this process's environment, the same
    value the hook runs with."""
    if _PLUGIN_ROOT_VARIABLE.search(operand):
        root = os.environ.get("CLAUDE_PLUGIN_ROOT", "")
        if not root:
            return None
        operand = _PLUGIN_ROOT_VARIABLE.sub(lambda _match: root, operand)
    if _UNRESOLVABLE.intersection(operand):
        return None
    path = os.path.expanduser(operand)
    if not os.path.isabs(path):
        if not call.cwd_is_reliable:
            return None
        anchor = os.path.realpath(call.cwd) if call.cwd else os.getcwd()
        path = os.path.join(anchor, path)
    return _canonical_path(path)
