#!/usr/bin/env python3
"""proto_push_guard — Claude Code PreToolUse hook, blocking.

Keeps prototype branches on the machine. It blocks a Bash command when a
parsed `git push` segment could send a prototype ref, and it fails
closed when it cannot tell.

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin
    Output: on a block, the reason on stderr only (exit 2); nothing otherwise
    Exit  : 2 to block, 0 to allow; an uncaught crash re-raises (exit 1) and is
            recorded as fail-open.

Best effort. A push it cannot read (config set in the same command, a script
on stdin, a built subcommand or refspec, a command the parser rejects) is
checked against the prototype branches that exist, so only a command that
could send one is blocked.

Not covered:
- Config set in an earlier tool call or in a config file on disk (an alias,
  `push.default=matching|upstream`, `remote.<n>.push|mirror`). The same set in
  this command (`-c`, `GIT_CONFIG_*`, `git config`, `include.path`,
  `git branch -u`) is covered.
- Shell aliases and functions from the user's rc file (an oh-my-zsh `gp`).
- A script the command only names (`make deploy`, a script file run by path).
- A separate clone reached by a `cd` or wrapper chdir the scan does not know,
  and any `cd` in a command the parser rejects: only the starting directory
  is checked.
- A time budget over all git probes; each probe has its own timeout.
- Arithmetic on a variable set in an earlier tool call (`(( n = y ))`,
  `$((y))`): bash runs a command hidden in its array subscript.
  `declare -i` and `let` on an expanded value are covered.
- A crash in the hook itself: it exits non-blocking (fail-open).
- `git send-pack`, and a person who runs git in their own terminal.

The prefix literal lives in `lib/proto_branch.py`.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it

    def guarded(main, hook, on_error=None):
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error


import bash_segments  # type: ignore[import-not-found]
from git_push_args import (  # type: ignore[import-not-found]
    GIT,
    GIT_PUSH,
    PUSH,
    Push,
    command_name,
    git_subcommand,
    is_push_config_key,
    parse_push,
)
from hook_output import block  # type: ignore[import-not-found]
from proto_branch import (  # type: ignore[import-not-found]
    HEADS_PREFIX,
    PROTO_PREFIX,
    branch_name,
    is_proto_destination,
)
from stdin_json import read_stdin_json  # type: ignore[import-not-found]

# True when the reason names a way to lift the guard: the block then tells the
# model to ask the user. The only way out is graduate, so no.
USER_REMEDY = False

_PROBE_TIMEOUT_SECONDS = 10
_BLOCK_PREFIX = "[BLOCK] proto_push_guard:"
# A word an expansion builds: the scan cannot read its value.
_EXPANSION_MARKERS = ("$", "`")

# Runs `git -C <directory> <args>`; stdout, or None when git fails or the
# directory is unknown (None).
Probe = Callable[[str | None, list[str]], str | None]

# `GIT_CONFIG_COUNT=`, `GIT_CONFIG_KEY_0=`, `GIT_CONFIG_GLOBAL=`, `GIT_CONFIG=`
# and the like, read from an assignment word: the command sets git
# configuration the scan cannot read.
_ENV_CONFIG_ASSIGNMENT_RE = re.compile(r"GIT_CONFIG(?:_\w+)?=", re.IGNORECASE)
# Ref names cannot hold these, so a refspec word that does is a shell glob.
_SHELL_GLOB_RE = re.compile(r"[?\[]")
_GLOB_REASON = "a refspec word holds a shell glob"
_CONFIG_SET_REASON = "git configuration is set in this command"
_WRAPPED_GIT_REASON = "git runs inside another command"
_COMMAND_STRING_REASON = "a command string runs git inside another command"
_STDIN_SCRIPT_REASON = "a script is read from stdin"
# `GIT_DIR=` / `GIT_WORK_TREE=` / `GIT_COMMON_DIR=` anywhere, `env -C <dir>` /
# `env -C<dir>` / `env --chdir=<dir>` and `sudo -D <dir>` / `sudo --chdir=<dir>`
# after only assignments and other options.
_ENV_REDIRECT_RE = re.compile(
    r"\bGIT_(?:DIR|WORK_TREE|COMMON_DIR)="
    r"|\benv(?:\s+(?:\w+=\S*|-u\s*\S+|-[^\sCu]\S*))*\s+(?:-\w*C|--chdir)"
    # The option alternatives are disjoint so a long `sudo -u -u ...` run
    # cannot backtrack exponentially.
    r"|\bsudo(?:\s+(?:\w+=\S*|-[ugGhprRtTUC]\s*\S+|-[^\sDugGhprRtTUC]\S*))*"
    r"\s+(?:-\w*D|--chdir)"
)
# The text of an unparseable command that may hold a push once quoting is gone.
_UNPARSED_PUSH_RE = re.compile(rf"\b{GIT}\b|\b{PUSH}\b", re.IGNORECASE)
_QUOTE_CHARS_RE = re.compile(r"['\"\\]")
_GIT_WORD_RE = re.compile(rf"\b{GIT}\b", re.IGNORECASE)
_PUSH_WORD_RE = re.compile(rf"\b{PUSH}\b", re.IGNORECASE)
# Long shell options that take the next word as their value.
_SHELL_VALUE_OPTIONS = frozenset({"--rcfile", "--init-file"})
# Shells and interpreters that read a script from stdin when given no script.
_SHELL_NAME_RE = re.compile(r"(?:ba|z|da|k|c|tc|a)?sh")
_STDIN_INTERPRETER_RE = re.compile(
    r"python[\d.]*|node(?:js)?|perl|ruby|php|lua|deno|bun|pwsh|powershell"
)
_SHELL_STDIN_FLAG_RE = re.compile(r"-[A-Za-z]*s[A-Za-z]*")
# A git subcommand as git spells one; anything else (`$CMD`, `{}`) is built.
_PLAIN_SUBCOMMAND_RE = re.compile(r"[A-Za-z][\w-]*")
# Words that make a command run a string argument as a command, compared
# case-sensitively and without any `=value` (`--exec="git push"`, `-Command`).
# Case matters: `git -C dir` is a directory, not a command string.
_COMMAND_STRING_MARKERS = frozenset(
    {
        "-exec",
        "-execdir",
        "-ok",
        "-okdir",
        "foreach",
        "--exec",
        "-x",
        "-c",
        "-Command",
        "-command",
        "--command",
        "run",
        "exec",
    }
)
# Markers that run code only for an interpreter (`node -e`, `perl -E`); for
# other commands (`sed -e`, `grep -e`) they name an expression.
_EVAL_MARKERS = frozenset({"-e", "-E", "--eval"})
_EVAL_RUNNER_RE = re.compile(rf"{_STDIN_INTERPRETER_RE.pattern}|osascript")
# Short options whose command string may follow in the same word (`-x'git push'`).
_ATTACHED_COMMAND_OPTIONS = ("-x", "-c")
_ATTACHED_EVAL_OPTIONS = ("-e", "-E")
# Commands that print or look up their arguments and never run them.
_NON_RUNNERS = frozenset(
    {
        "echo", "printf", "man", "grep", "rg", "which", "type", "cat", "ls",
        "less", "head", "tail", "tldr", "git-help",
    }
)  # fmt: skip
# Options that make one of those commands run a program after all
# (`man -P <pager>`, `rg --pre <command>`).
_NON_RUNNER_RUN_OPTIONS = {
    "man": ("-P", "--pager", "-H", "--html"),
    "rg": ("--pre",),
}
# Script operands that name stdin.
_STDIN_SCRIPT_PATHS = frozenset({"-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"})
# Builtins that evaluate their arguments as arithmetic, which runs a command
# substitution hidden in an array subscript (`declare -i n=$y`, `let n=$y`).
_ARITHMETIC_BUILTINS = frozenset({"let"})
_ARITHMETIC_DECLARE_BUILTINS = frozenset(
    {"declare", "typeset", "local", "export", "readonly"}
)
# `git config` options and subcommands that only read.
_CONFIG_READ_OPTIONS = frozenset(
    {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list"}
)
_CONFIG_READ_SUBCOMMANDS = frozenset({"get", "list"})
# Options that set the upstream of a branch, by subcommand.
_UPSTREAM_LONG_OPTIONS = frozenset({"--set-upstream-to", "--set-upstream", "--track"})
_UPSTREAM_SHORT_OPTIONS = {"branch": "ut", "checkout": "t", "switch": "t"}
_MAX_WORD_DEPTH = 3


# --- git probes -------------------------------------------------------------


def git_probe(directory: str | None, args: list[str]) -> str | None:
    if directory is None:
        return None
    try:
        done = subprocess.run(
            ["git", "-C", directory, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=_PROBE_TIMEOUT_SECONDS,
        )
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ):  # ValueError: NUL in an argument
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _current_branch(probe: Probe, directory: str | None) -> str | None:
    ref = probe(directory, ["symbolic-ref", "-q", "HEAD"])
    return branch_name(ref) if ref else None


def _proto_branches(probe: Probe, directory: str | None) -> list[str] | None:
    refs = probe(
        directory,
        ["for-each-ref", "--format=%(refname)", f"{HEADS_PREFIX}{PROTO_PREFIX}"],
    )
    if refs is None:
        return None
    return [branch_name(ref) for ref in refs.splitlines() if ref]


# --- messages ---------------------------------------------------------------


def _proto_message(branch: str, unseen_reason: str = "") -> str:
    reach = (
        f", and this command is not fully visible ({unseen_reason}) so it may push it"
        if unseen_reason
        else ""
    )
    return (
        f"{_BLOCK_PREFIX} {branch} is a local-only prototype branch and "
        f"must not be pushed{reach}. Run /web-prototype graduate to publish a "
        "handoff branch for review instead.\n"
    )


def _unchecked_message(why: str) -> str:
    return (
        f"{_BLOCK_PREFIX} the branch could not be checked ({why}), so "
        "this push is blocked in case it sends a local-only prototype branch. "
        "Name the branch to push, or run it where the current branch can be "
        "read.\n"
    )


# --- decision ---------------------------------------------------------------


def _has_expansion(text: str) -> bool:
    return any(marker in text for marker in _EXPANSION_MARKERS) or bool(
        bash_segments.DYNAMIC_WORD_RE.search(text)
    )


def _resolve_directory(base: str | None, target: str) -> str | None:
    if _has_expansion(target) or target == "-":
        return None
    expanded = os.path.expanduser(target)
    if os.path.isabs(expanded):
        return os.path.normpath(expanded)
    return None if base is None else os.path.normpath(os.path.join(base, expanded))


def _effective_directories(bases: list[str | None], push: Push) -> list[str | None]:
    if push.is_redirected:
        return [None]  # --git-dir/--work-tree: no directory names the repository
    directories: list[str | None] = []
    for base in bases:
        directory = base
        for target in push.directories:
            directory = _resolve_directory(directory, target)
        directories.append(directory)
    return list(dict.fromkeys(directories))


def _check_branch(probe: Probe, directories: list[str | None]) -> str | None:
    """Block when HEAD in any of `directories` is a prototype branch or unreadable."""
    for directory in directories:
        branch = _current_branch(probe, directory)
        if branch is None:
            return _unchecked_message("the current branch could not be read")
        if is_proto_destination(branch):
            return _proto_message(branch)
    return None


def _check_upstream(probe: Probe, directories: list[str | None]) -> str | None:
    """Block when the current branch in any of `directories` is a prototype
    branch or unreadable, or its upstream is a prototype branch."""
    for directory in directories:
        branch = _current_branch(probe, directory)
        if branch is None:
            return _unchecked_message("the current branch could not be read")
        if is_proto_destination(branch):
            return _proto_message(branch)
        merge = probe(directory, ["config", "--get", f"branch.{branch}.merge"])
        if merge is not None and is_proto_destination(merge):
            return _proto_message(branch_name(merge))
    return None


def _check_existing_proto(
    probe: Probe, directories: list[str | None], unseen_reason: str = ""
) -> str | None:
    for directory in directories:
        branches = _proto_branches(probe, directory)
        if branches is None:
            return _unchecked_message(
                "the local prototype branches could not be listed"
            )
        if branches:
            return _proto_message(branches[0], unseen_reason)
    return None


def _glob_destination(source: str, destination: str, ref: str) -> str | None:
    """Where pushing the glob `source:destination` sends the local `ref`, or
    None when `source` does not match it. An empty `destination` keeps the name."""
    head, _star, tail = source.partition("*")
    for name in (ref, branch_name(ref)):
        fits = len(name) >= len(head) + len(tail)
        if fits and name.startswith(head) and name.endswith(tail):
            captured = name[len(head) : len(name) - len(tail)]
            return destination.replace("*", captured, 1) if destination else name
    return None


def _check_glob(
    source: str, destination: str, probe: Probe, directories: list[str | None]
) -> str | None:
    """Block when a local ref the glob matches would land on a prototype
    branch. The remote branch need not exist: git creates it."""
    for directory in directories:
        refs = probe(directory, ["for-each-ref", "--format=%(refname)"])
        if refs is None:
            return _unchecked_message("the local refs could not be listed")
        for ref in refs.splitlines():
            sent = _glob_destination(source, destination, ref)
            if sent is not None and is_proto_destination(sent):
                return _proto_message(branch_name(sent))
    return None


def _check_refspec(
    spec: str, probe: Probe, directories: list[str | None]
) -> str | None:
    spec = spec.removeprefix("+")
    if _SHELL_GLOB_RE.search(spec):
        return _check_existing_proto(probe, directories, _GLOB_REASON)
    source, colon, destination = spec.partition(":")
    if colon and not source and not destination:
        # `:` is the matching refspec: every branch the remote also has.
        return _check_existing_proto(probe, directories)
    if colon and _has_expansion(destination):
        return _unchecked_message("a refspec destination is built by an expansion")
    if "*" in source:
        return _check_glob(source, destination if colon else "", probe, directories)
    target = destination or source
    if not destination and (target in ("HEAD", "@") or "@{" in target):
        # A name with no destination (`HEAD`, `HEAD:`) pushes to the branch the
        # name resolves to.
        if target in ("HEAD", "@"):
            return _check_branch(probe, directories)
        for directory in directories:
            resolved = probe(directory, ["rev-parse", "--symbolic-full-name", target])
            if resolved is None:
                return _unchecked_message(f"{target} could not be resolved")
            if is_proto_destination(resolved):
                return _proto_message(branch_name(resolved))
        return None
    if is_proto_destination(target):
        return _proto_message(branch_name(target))
    return None


def _check_push(push: Push, bases: list[str | None], probe: Probe) -> str | None:
    if push.unreadable_reason:
        return _unchecked_message(push.unreadable_reason)
    if push.may_be_alias:
        return None  # the caller checks the prototype branches that exist
    directories = _effective_directories(bases, push)
    # `-c remote.<n>.push=<refspec>` sends its refspec like one on the command line.
    for spec in (*push.config_refspecs, *push.refspecs):
        if (message := _check_refspec(spec, probe, directories)) is not None:
            return message
    if push.is_bulk:
        return _check_existing_proto(probe, directories)
    if not push.refspecs and not push.pushes_tags:
        if push.follows_upstream:
            return _check_upstream(probe, directories)
        return _check_branch(probe, directories)
    return None


def _cd_target(argv: list[str]) -> str:
    operands = [word for word in argv[1:] if word == "-" or not word.startswith("-")]
    return operands[0] if operands else "~"


def _runs_unseen_script(segment: bash_segments.Segment) -> bool:
    return segment.cmd == "eval" or segment.opaque_reason in (
        bash_segments.OPAQUE_COMMAND_WORD,
        bash_segments.OPAQUE_BUILT_SCRIPT,
    )


def _runs_a_program(argv: list[str]) -> bool:
    """True for a print-or-look-up command given an option that runs a program
    (`man -P 'git push ...'`, `rg --pre git`)."""
    options = _NON_RUNNER_RUN_OPTIONS.get(command_name(argv[0]), ())
    for word in argv[1:]:
        name = word.partition("=")[0]
        # A short option may sit in a cluster (`man -aP 'cmd'`).
        in_cluster = not word.startswith("--") and any(
            word.startswith("-") and option[1] in word[1:]
            for option in options
            if not option.startswith("--")
        )
        if name in options or in_cluster:
            return True
    return False


def _only_prints(argv: list[str]) -> bool:
    """True for a command that only prints or looks up its arguments."""
    return (
        bool(argv)
        and command_name(argv[0]) in _NON_RUNNERS
        and not _runs_a_program(argv)
    )


def _git_tails(argv: list[str]) -> list[tuple[int, list[str]]]:
    """`(index, argv[index:])` for every word that runs git or `git-push`, so
    a wrapper (`xcrun git push`, `uv run git push`) does not hide the push.
    A command that only prints or looks up its arguments has none."""
    if _only_prints(argv):
        return []
    return [
        (index, argv[index:])
        for index, word in enumerate(argv)
        if command_name(word) in (GIT, GIT_PUSH)
    ]


def _after_subcommand(tail: list[str], subcommand: str) -> list[str]:
    """The words after the first word that spells `subcommand` (lowercased)."""
    names = [word.lower() for word in tail]
    return tail[names.index(subcommand) + 1 :]


def _reads_config_only(args: list[str]) -> bool:
    """True for `git config --get ...`, `--list` and the `get`/`list` subcommands."""
    operands = [word for word in args if not word.startswith("-")]
    return any(word in _CONFIG_READ_OPTIONS for word in args) or (
        bool(operands) and operands[0] in _CONFIG_READ_SUBCOMMANDS
    )


def _sets_upstream(subcommand: str, args: list[str]) -> bool:
    """True for `git branch -u <upstream>`, `--set-upstream-to` and `--track`,
    and `git checkout|switch --track`: they write `branch.<n>.merge`."""
    shorts = _UPSTREAM_SHORT_OPTIONS.get(subcommand)
    if shorts is None:
        return False
    for word in args:
        if word == "--":
            break
        if word.startswith("--"):
            if word.partition("=")[0] in _UPSTREAM_LONG_OPTIONS:
                return True
        elif word.startswith("-") and any(flag in shorts for flag in word[1:]):
            return True
    return False


def _edits_push_config(argv: list[str]) -> bool:
    """True for `git config <push key> ...`, `git remote add --mirror ...` and a
    command that sets an upstream (`git branch -u ...`)."""
    for _index, tail in _git_tails(argv):
        subcommand = git_subcommand(tail)
        if (
            subcommand == "config"
            and any(map(is_push_config_key, tail[1:]))
            and not _reads_config_only(_after_subcommand(tail, subcommand))
        ):
            return True
        if subcommand and _sets_upstream(
            subcommand, _after_subcommand(tail, subcommand)
        ):
            return True
        if subcommand == "remote" and any(
            word.lower().startswith("--mirror") for word in tail[1:]
        ):
            return True
    return False


def _shell_words(text: str, depth: int = 0) -> list[str]:
    """The words of `text` with quoting resolved. A word that holds blanks (a
    command string a wrapper runs) is split again, a few levels deep."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError:
        words = text.split()
    if depth < _MAX_WORD_DEPTH:
        for word in [word for word in words if len(word.split()) > 1]:
            words.extend(_shell_words(word, depth + 1))
    return words


def _sets_config(words: list[str], segments: list[bash_segments.Segment]) -> bool:
    return any(_ENV_CONFIG_ASSIGNMENT_RE.match(word) for word in words) or any(
        _edits_push_config(segment.argv) for segment in segments
    )


@dataclass(frozen=True)
class _CommandEnv:
    """What the command text sets in the environment of the git it runs."""

    # GIT_DIR/GIT_WORK_TREE or `env -C`: no directory names the repository.
    is_redirected: bool = False
    # GIT_CONFIG_*, `git config <push key>` or `git remote add --mirror`: a push
    # may send more than it names, and an unknown subcommand may be an alias.
    sets_config: bool = False
    # The text holds a `git` word and a `push` word: a script it feeds to a
    # shell or interpreter on stdin may run a push.
    names_git_push: bool = False
    # The command's words with quoting resolved.
    words: tuple[str, ...] = ()


def _names_git_and_push(command: str) -> bool:
    text = _QUOTE_CHARS_RE.sub("", command)
    return bool(_GIT_WORD_RE.search(text) and _PUSH_WORD_RE.search(text))


def _command_env(command: str, segments: list[bash_segments.Segment]) -> _CommandEnv:
    words = _shell_words(command)
    return _CommandEnv(
        _ENV_REDIRECT_RE.search(command) is not None,
        _sets_config(words, segments),
        _names_git_and_push(command),
        tuple(words),
    )


def _config_names_proto(words: tuple[str, ...]) -> str | None:
    """Block when config set in this command names a prototype destination
    (`GIT_CONFIG_VALUE_0=HEAD:<prototype>`, `git config remote.o.push ...`):
    the push may send to it though no prototype branch exists yet."""
    for word in words:
        value = word.partition("=")[2] if "=" in word else word
        value = value.removeprefix("+")
        # A bare name pushes a local branch of that name, which the check for
        # existing prototype branches covers; a mapping can create one.
        if ":" in value and is_proto_destination(value):
            return _proto_message(
                branch_name(value.rpartition(":")[2]), _CONFIG_SET_REASON
            )
    return None


def _mentions_git_or_push(word: str) -> bool:
    lowered = word.lower()
    return GIT in lowered or PUSH in lowered


def _script_operands(args: list[str], is_shell: bool) -> list[str]:
    """The non-option words, skipping a shell option's value (`-o pipefail`,
    `-euo pipefail`, `-O extglob`, `--rcfile f`) so it is not read as a script."""
    operands: list[str] = []
    skip = False
    for word in args:
        if skip:
            skip = False
        elif word == "-" or not word.startswith("-"):
            operands.append(word)
        elif is_shell and (
            word in _SHELL_VALUE_OPTIONS
            or (not word.startswith("--") and word[-1] in "oO")
        ):
            skip = True
    return operands


def _reads_stdin_script(segment: bash_segments.Segment) -> bool:
    """True for a shell or interpreter given no script, so it reads one from
    stdin (`bash <<EOF`, `... | sh`, `python3 -`)."""
    if not segment.argv:
        return False
    name = command_name(segment.argv[0])
    is_shell = _SHELL_NAME_RE.fullmatch(name) is not None
    if not is_shell and _STDIN_INTERPRETER_RE.fullmatch(name) is None:
        return False
    args = segment.argv[1:]
    operands = _script_operands(args, is_shell)
    return (
        not operands
        or any(operand in _STDIN_SCRIPT_PATHS for operand in operands)
        or (is_shell and any(map(_SHELL_STDIN_FLAG_RE.fullmatch, args)))
    )


def _is_dynamic_git(tail: list[str], segment: bash_segments.Segment) -> bool:
    """True when `git` runs with a subcommand the scan cannot read, in a segment
    whose arguments or environment can change what runs (`xargs git`,
    `git $CMD`, `git "$@"`)."""
    if not (segment.untrusted_reason or segment.opaque_reason):
        return False
    if command_name(tail[0]) != GIT:
        return False
    subcommand = git_subcommand(tail)
    return subcommand is None or _PLAIN_SUBCOMMAND_RE.fullmatch(subcommand) is None


def _attached_options(runs_eval: bool, is_git: bool) -> tuple[str, ...]:
    """The short markers whose command string may follow in the same word."""
    options = _ATTACHED_COMMAND_OPTIONS + (_ATTACHED_EVAL_OPTIONS if runs_eval else ())
    return tuple(option for option in options if not (is_git and option == "-c"))


def _is_command_string_word(word: str, runs_eval: bool, is_git: bool = False) -> bool:
    """True for a word that makes the command run a string argument: a marker,
    with or without `=value`, or a short marker with the string attached.
    `runs_eval` adds the interpreter-only markers (`-e`, `--eval`); `is_git`
    drops `-c`, which sets config for git."""
    option = word.partition("=")[0]
    if is_git and option == "-c":
        return False
    if option in _COMMAND_STRING_MARKERS or (runs_eval and option in _EVAL_MARKERS):
        return True
    return len(word) > 2 and word.startswith(_attached_options(runs_eval, is_git))


def _names_git_push(word: str) -> bool:
    """True when a word holds `git` and `push` as words (`'git push fork x'`),
    not as parts of a longer name (`test_git_push_args.py`)."""
    return bool(_GIT_WORD_RE.search(word) and _PUSH_WORD_RE.search(word))


def _evaluates_arithmetic(argv: list[str]) -> bool:
    """True for `let ...` or `declare -i ...` (and its kin) given an expanded
    value: arithmetic on it runs a command hidden in an array subscript."""
    if not argv or not any(_has_expansion(word) for word in argv[1:]):
        return False
    name = command_name(argv[0])
    if name in _ARITHMETIC_BUILTINS:
        return True
    return name in _ARITHMETIC_DECLARE_BUILTINS and any(
        word.startswith("-") and not word.startswith("--") and "i" in word[1:]
        for word in argv[1:]
    )


def _may_run_unseen_push(segment: bash_segments.Segment) -> bool:
    """True when a segment whose push the scan did not read may still run one."""
    if _evaluates_arithmetic(segment.argv):
        return True
    if segment.opaque_reason:
        return _runs_unseen_script(segment) or any(
            _mentions_git_or_push(word) for word in segment.argv
        )
    if segment.untrusted_reason and _runs_unseen_script(segment):
        return True
    # A segment with no command word (`> out.log`, `i=$((i+1))`) runs nothing.
    if not segment.argv:
        return False
    # A plain command that runs a string argument (`find -exec sh -c '...'`,
    # `git submodule foreach '...'`) and a string argument that is a git push.
    name = command_name(segment.argv[0])
    if name in _NON_RUNNERS:
        # `man -P 'git push ...'` runs its pager, `rg --pre git` runs git on
        # each file it searches: any git or push word may become a push.
        return _runs_a_program(segment.argv) and any(
            _mentions_git_or_push(word) for word in segment.argv[1:]
        )
    runs_eval = _EVAL_RUNNER_RE.fullmatch(name) is not None
    # For git itself `-c` sets config (checked elsewhere); it runs no string.
    is_git = name == GIT
    words = segment.argv[1:]
    if not any(_is_command_string_word(word, runs_eval, is_git) for word in words):
        return False
    # `-x'git push'` arrives as one word, `-xgit push`: read it without the option.
    attached = _attached_options(runs_eval, is_git)
    return any(
        _names_git_push(word[2:] if word.startswith(attached) else word)
        for word in words
    )


def _check_segment(
    segment: bash_segments.Segment,
    bases: list[str | None],
    probe: Probe,
    env: _CommandEnv,
) -> str | None:
    unseen_reason = segment.opaque_reason or segment.untrusted_reason
    command_words = env.words
    found_push = False
    is_dynamic_git = False
    for index, tail in _git_tails(segment.argv):
        push = parse_push(tail, config_set=env.sets_config)
        if push is None:
            is_dynamic_git = is_dynamic_git or _is_dynamic_git(tail, segment)
            continue
        found_push = True
        if env.is_redirected:
            push = replace(push, is_redirected=True)
        if (message := _check_push(push, bases, probe)) is not None:
            return message
        # What the scan cannot see in the command may still send a prototype
        # branch, but only one that exists.
        reason = (
            _CONFIG_SET_REASON
            if env.sets_config or push.sets_config
            else _WRAPPED_GIT_REASON
            if index
            else unseen_reason
        )
        if reason == _CONFIG_SET_REASON and (
            message := _config_names_proto(command_words)
        ):
            return message
        if reason:
            directories = _effective_directories(bases, push)
            if (
                message := _check_existing_proto(probe, directories, reason)
            ) is not None:
                return message
    is_stdin_script = env.names_git_push and _reads_stdin_script(segment)
    if not found_push and (
        is_dynamic_git or is_stdin_script or _may_run_unseen_push(segment)
    ):
        # A push the scan cannot read can only send a prototype branch that exists.
        fallback = _STDIN_SCRIPT_REASON if is_stdin_script else _COMMAND_STRING_REASON
        return _check_existing_proto(probe, bases, unseen_reason or fallback)
    return None


def decide(command: str, cwd: str, probe: Probe = git_probe) -> str | None:
    """The block message for `command` run in `cwd`, or None to allow it."""
    try:
        segments = bash_segments.parse(command)
    except (bash_segments.Unparseable, RecursionError) as error:
        unquoted = _QUOTE_CHARS_RE.sub("", command)
        if _UNPARSED_PUSH_RE.search(unquoted) is None:
            return None
        why = "the command could not be parsed: " + (
            "the command nests too deeply"
            if isinstance(error, RecursionError)
            else str(error)
        )
        branches = _proto_branches(probe, cwd)
        # A command that names a prototype branch may create it on the remote;
        # any other can only send one that exists.
        # A push whose destination an expansion builds may name one too.
        builds_push = _PUSH_WORD_RE.search(unquoted) and _has_expansion(command)
        if branches is None or PROTO_PREFIX in unquoted or builds_push:
            return _unchecked_message(why)
        return _proto_message(branches[0], why) if branches else None
    # A `cd` may sit in a subshell that ends before a later push, so a bare
    # push is checked in the starting directory and in every directory so far.
    bases: list[str | None] = [cwd]
    env = _command_env(command, segments)
    for segment in segments:
        if segment.cmd in ("cd", "pushd") and not segment.opaque_reason:
            bases.append(_resolve_directory(bases[-1], _cd_target(segment.argv)))
        elif (message := _check_segment(segment, bases, probe, env)) is not None:
            return message
    return None


def main() -> int:
    payload = read_stdin_json(gate=True)
    if payload is None:
        return 0
    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        return 0
    reason = decide(command, payload.get("cwd") or os.getcwd())
    if reason is None:
        return 0
    return block(reason, stdout=False, user_remedy=USER_REMEDY)


if __name__ == "__main__":
    sys.exit(guarded(main, "proto_push_guard"))
