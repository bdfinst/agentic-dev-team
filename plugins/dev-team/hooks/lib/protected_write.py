"""protected_write — which tool calls write to a protected file.

The shared matcher behind the write guards: `boundary_events_write_guard.py`
for the boundary-events ledger, `pr_gate_write_guard.py` for the PR review
gate file and the round ledger. A guard builds one `ProtectedPath` from the
file's name and asks it two questions:

- `targets_path(file_path, cwd, locations)`: does a Write/Edit-style
  `file_path` name the protected file?
- `bash_writes(command)`: may a Bash command text write to it?

The Bash check denies by default. A command that names the file is allowed
only when every statement that names it is one of:

- a read-only program (`cat`, `grep`, `ls`, `git log`, ...) with no output
  redirect aimed at the file;
- `rm`, when the `ProtectedPath` allows deleting the file, or a `cp`/`mv`
  that has the file only as a source (`mv` counts as a delete);
- an invocation of one of the file's sanctioned writer scripts.

Every other statement that names the file blocks, whatever its shape: a
write by an interpreter, `ln`, `install`, `rsync`, a variable assignment, or
a path built by `$(...)` all fall to the default. A name that never appears
literally (a glob, a name assembled at run time) is not matched. This is a
lexical guard, not a sandbox: it raises the cost of a direct write.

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

import artifact_paths

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the guard runs without it

    def guarded(main, hook, on_error=None):
        """`hook_runner.guarded`'s stand-in: run `main()`, and return `on_error`
        (or re-raise when it is None) when it raises."""
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error


#: A command that names the file and is longer than this many characters
#: blocks without parsing.
MAX_COMMAND_CHARS = 64 * 1024

_PATH_FIELDS = ("file_path", "path", "notebook_path")
_STATEMENT_SEPARATORS = re.compile(r"[;&|\n\r]")
_SUBSTITUTIONS = ("$(", "`", "<(", ">(")
#: Programs that only read what they are given.
_READ_ONLY_PROGRAMS = frozenset(
    {
        "cat",
        "head",
        "tail",
        "less",
        "more",
        "grep",
        "rg",
        "ls",
        "stat",
        "test",
        "[",
        "[[",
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
#: `find` primaries that run a command or write a file.
_FIND_WRITE_PRIMARIES = frozenset(
    {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fls"}
)
_CASE_INSENSITIVE_PLATFORMS = ("darwin", "win32")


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


def _comparable(path: str) -> str:
    """`path` resolved through symlinks, and casefolded on a platform whose
    filesystem ignores case."""
    resolved = os.path.realpath(path)
    return (
        resolved.casefold() if sys.platform in _CASE_INSENSITIVE_PLATFORMS else resolved
    )


def _program_name(token: str) -> str:
    return token.strip("\"'")


def _is_option(token: str) -> bool:
    return token.startswith("-")


def _names_target_directory(token: str) -> bool:
    """True for `-t`, a short-option cluster holding `t`, or
    `--target-directory`: a `cp`/`mv` form whose last operand is not the
    destination."""
    if token.startswith("--"):
        return token.startswith("--target-directory")
    return token.startswith("-") and "t" in token[1:]


class ProtectedPath:
    """A file that only its own writer may write.

    `name_regex` matches the file's name, with any boundary the caller needs
    (for example a lookahead that keeps `<name>.bak` out); it is matched
    case-insensitively. `allow_delete` lets `rm`, and a `mv` that moves the
    file away, through: only writes that change what the file holds count.
    `sanctioned_scripts` are the base names of the scripts that write the file
    by design; a `python` invocation of one is allowed.
    """

    def __init__(
        self,
        name_regex: str,
        *,
        allow_delete: bool = False,
        sanctioned_scripts: tuple[str, ...] = (),
    ) -> None:
        self._name = re.compile(name_regex, re.IGNORECASE)
        self._allow_delete = allow_delete
        self._sanctioned_scripts = frozenset(sanctioned_scripts)

    def targets_path(
        self,
        file_path: str,
        cwd: str,
        locations: Callable[[str], Iterable[Path]],
    ) -> bool:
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
        wanted = _comparable(resolved)
        return any(_comparable(str(location)) == wanted for location in locations(cwd))

    def bash_writes(self, command: str) -> bool:
        """True when `command` may write the file: it names the file and a
        statement naming it is not one of the allowed forms (see the module
        docstring).

        A command that never names the file returns before any parsing. One
        that does and is over `MAX_COMMAND_CHARS` blocks. Splitting on a single
        character class and tokenizing on whitespace keep every step linear in
        the command's length.
        """
        if not command or not self._name.search(command):
            return False
        if len(command) > MAX_COMMAND_CHARS:
            return True
        return any(
            not self._statement_allowed(statement)
            for statement in _STATEMENT_SEPARATORS.split(command)
            if self._name.search(statement)
        )

    def _statement_allowed(self, statement: str) -> bool:
        if any(marker in statement for marker in _SUBSTITUTIONS):
            return False
        if self._redirects_into_file(statement):
            return False
        tokens = statement.split()
        program, args = tokens[0], tokens[1:]
        if program in _READ_ONLY_PROGRAMS:
            return True
        if program == "find":
            return not any(
                arg in _FIND_WRITE_PRIMARIES or arg.startswith("-fprint")
                for arg in args
            )
        if program == "git":
            return self._git_reads_only(args)
        if program == "rm":
            return self._allow_delete
        if program in ("cp", "mv"):
            return (
                program == "cp" or self._allow_delete
            ) and self._file_is_source_only(args)
        if program.startswith("python"):
            return self._runs_sanctioned_script(args)
        return False

    def _redirects_into_file(self, statement: str) -> bool:
        """True when the file's name follows an output redirect (`>`, `>>`,
        `>|`, `>&`, `&>`): any `>` ahead of the name counts."""
        start = statement.find(">")
        return start >= 0 and self._name.search(statement, start) is not None

    @staticmethod
    def _git_reads_only(args: list[str]) -> bool:
        subcommand = next((arg for arg in args if not _is_option(arg)), "")
        return subcommand in _READ_ONLY_GIT_SUBCOMMANDS and not any(
            arg.startswith("--output") for arg in args
        )

    def _file_is_source_only(self, args: list[str]) -> bool:
        """True when `cp`/`mv` operands name the file only as a source, so the
        file is read or moved away and never written."""
        if any(_names_target_directory(arg) for arg in args if _is_option(arg)):
            return False
        operands = [arg for arg in args if not _is_option(arg)]
        return len(operands) >= 2 and not self._name.search(operands[-1])

    def _runs_sanctioned_script(self, args: list[str]) -> bool:
        script = next((arg for arg in args if not _is_option(arg)), "")
        return os.path.basename(_program_name(script)) in self._sanctioned_scripts
