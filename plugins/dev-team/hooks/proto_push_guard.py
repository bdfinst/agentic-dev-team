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

Best effort. Not covered: a push that runs inside a script or tool the command
only names (`make deploy`), a script piped into a shell, a git alias set in
a config file, a push the repository config redirects (`push.default=matching|upstream`,
`remote.<n>.push`, `remote.<n>.mirror`; the same options passed with `-c` are
covered, and so is any `GIT_CONFIG_*` assignment or `git config` of those keys
in the same command, which is checked against the prototype branches that
exist), an alias or `GIT_CONFIG_*` set in an earlier tool call, a refspec word
built wholly by an expansion (`"$SPEC"` can name a prototype destination; only
a prototype branch that exists is checked), a subcommand built by an
expansion, `git send-pack`, and a `cd` the scan cannot see. It cannot stop a
person who runs git in their own terminal.

The prefix literal lives in `lib/proto_branch.py`.
"""

from __future__ import annotations

import os
import re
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
from git_push_args import GIT, PUSH, Push, parse_push  # type: ignore[import-not-found]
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

# `GIT_CONFIG_KEY_<n>=alias.p` and `GIT_CONFIG_PARAMETERS='alias.p=...'` in the command text.
_ENV_ALIAS_RE = re.compile(
    r"GIT_CONFIG_(?:KEY_\d+|PARAMETERS)=['\"]*alias\.([^\s='\"]+)", re.IGNORECASE
)
# `GIT_CONFIG_COUNT=`, `GIT_CONFIG_GLOBAL=`, `GIT_CONFIG=` and the like: the
# command text sets git configuration the scan cannot read.
_ENV_CONFIG_RE = re.compile(r"\bGIT_CONFIG(?:_\w+)?=")
# A `git config` key that changes what a push sends.
_PUSH_CONFIG_KEY_RE = re.compile(
    r"(?:remote\..+\.(?:push|mirror)|push\..+)", re.IGNORECASE
)
# Ref names cannot hold these, so a refspec word that does is a shell glob.
_SHELL_GLOB_RE = re.compile(r"[?\[]")
_GLOB_REASON = "a refspec word holds a shell glob"
_CONFIG_SET_REASON = "git configuration is set in this command"
_WRAPPED_GIT_REASON = "git runs inside another command"
# `GIT_DIR=` / `GIT_WORK_TREE=` anywhere, and `env -C <dir>` / `env --chdir=<dir>`
# after only assignments and other options.
_ENV_REDIRECT_RE = re.compile(
    r"\bGIT_(?:DIR|WORK_TREE)="
    r"|\benv(?:\s+(?:\w+=\S*|-u\s*\S+|-[^\sCu]\S*))*\s+(?:-C|--chdir)\b"
)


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
    return any(marker in text for marker in _EXPANSION_MARKERS)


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
    if push.has_unreadable_alias:
        return _unchecked_message("a git alias runs a command the scan cannot see")
    directories = _effective_directories(bases, push)
    for spec in push.refspecs:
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


def _wraps_git_push(argv: list[str]) -> bool:
    """True when a word after the command word is git and a later word is `push`:
    `xcrun git push`, `ssh host git push`."""
    for index, word in enumerate(argv[1:], start=1):
        if os.path.basename(word).lower() == GIT and PUSH in argv[index + 1 :]:
            return True
    return False


def _sets_push_config(segment: bash_segments.Segment) -> bool:
    """True for `git config <push key> ...`."""
    argv = segment.argv
    if segment.cmd.lower() != GIT or "config" not in argv:
        return False
    keys = argv[argv.index("config") + 1 :]
    return any(_PUSH_CONFIG_KEY_RE.fullmatch(key) for key in keys)


@dataclass(frozen=True)
class _CommandEnv:
    """What the command text sets in the environment of the git it runs."""

    aliases: frozenset[str] = frozenset()
    # GIT_DIR/GIT_WORK_TREE or `env -C`: no directory names the repository.
    is_redirected: bool = False
    # GIT_CONFIG_* or `git config <push key>`: a push may send more than it names.
    sets_config: bool = False


def _command_env(command: str, segments: list[bash_segments.Segment]) -> _CommandEnv:
    return _CommandEnv(
        frozenset(name.lower() for name in _ENV_ALIAS_RE.findall(command)),
        _ENV_REDIRECT_RE.search(command) is not None,
        _ENV_CONFIG_RE.search(command) is not None
        or any(_sets_push_config(segment) for segment in segments),
    )


def _check_segment(
    segment: bash_segments.Segment,
    bases: list[str | None],
    probe: Probe,
    env: _CommandEnv,
) -> str | None:
    push = parse_push(segment.argv, env.aliases)
    if push is not None and env.is_redirected:
        push = replace(push, is_redirected=True)
    if push is not None and (message := _check_push(push, bases, probe)) is not None:
        return message
    if push is not None and env.sets_config:
        # The configuration may make this push send a prototype branch.
        return _check_existing_proto(
            probe, _effective_directories(bases, push), _CONFIG_SET_REASON
        )
    unseen_reason = segment.opaque_reason or segment.untrusted_reason
    if not unseen_reason and push is None and _wraps_git_push(segment.argv):
        return _check_existing_proto(probe, bases, _WRAPPED_GIT_REASON)
    # `push` as a word only matters where git runs it: a git segment that
    # `parse_push` read as a push, or one whose command word is hidden.
    mentions_push = push is not None or (
        bool(segment.opaque_reason) and PUSH in segment.argv
    )
    if unseen_reason and (mentions_push or _runs_unseen_script(segment)):
        # A push the scan cannot read can only send a prototype branch that exists.
        directories = bases if push is None else _effective_directories(bases, push)
        return _check_existing_proto(probe, directories, unseen_reason)
    return None


def decide(command: str, cwd: str, probe: Probe = git_probe) -> str | None:
    """The block message for `command` run in `cwd`, or None to allow it."""
    try:
        segments = bash_segments.parse(command)
    except bash_segments.Unparseable as error:
        if re.search(rf"\b{PUSH}\b", command):
            return _unchecked_message(f"the command could not be parsed: {error}")
        return None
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
