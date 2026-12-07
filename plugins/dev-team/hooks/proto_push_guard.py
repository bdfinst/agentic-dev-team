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
a config file, a push the repository config redirects (`push.default=matching`,
`remote.<n>.push`, `branch.<n>.pushRemote`; `-c push.default=matching|upstream`
and `-c remote.<n>.push` are covered), an alias or `GIT_CONFIG_*` set in an
earlier tool call, a refspec word built wholly by an expansion (`"$SPEC"` can
name a prototype destination; only a prototype branch that exists is checked),
a subcommand built by an expansion, `git send-pack`, and a `cd` the scan cannot
see. It cannot stop a person who runs git in their own terminal.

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
from hook_output import block  # type: ignore[import-not-found]
from proto_branch import PROTO_PREFIX, is_proto_ref  # type: ignore[import-not-found]
from stdin_json import read_stdin_json  # type: ignore[import-not-found]

# True when the reason names a way to lift the guard: the block then tells the
# model to ask the user. The only way out is graduate, so no.
USER_REMEDY = False

_HEADS = "refs/heads/"
_PROBE_TIMEOUT_SECONDS = 10

# Runs `git -C <directory> <args>`; stdout, or None when git fails or the
# directory is unknown (None).
Probe = Callable[[str | None, list[str]], str | None]

# git options that take the next word as their value.
_GIT_VALUE_OPTIONS = {"--namespace", "--super-prefix", "--exec-path"}
_GIT_REDIRECTING_OPTIONS = {"--git-dir", "--work-tree"}
# `git push` options that take the next word as their value.
_PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}
_BULK_OPTIONS = {"--all", "--branches", "--mirror"}
_MAX_ALIAS_DEPTH = 10
# An alias whose expansion the scan cannot read (a shell command, or the environment).
_UNREADABLE_ALIAS = "!"
# `GIT_CONFIG_KEY_<n>=alias.p` and `GIT_CONFIG_PARAMETERS='alias.p=...'` in the command text.
_ENV_ALIAS_RE = re.compile(
    r"GIT_CONFIG_(?:KEY_\d+|PARAMETERS)=['\"]*alias\.([^\s='\"]+)", re.IGNORECASE
)
# `GIT_DIR=` / `GIT_WORK_TREE=` anywhere, and `env -C <dir>` / `env --chdir=<dir>`
# after only assignments and other options.
_ENV_REDIRECT_RE = re.compile(
    r"\bGIT_(?:DIR|WORK_TREE)="
    r"|\benv(?:\s+(?:\w+=\S*|-u\s*\S+|-[^\sCu]\S*))*\s+(?:-C|--chdir)\b"
)


@dataclass(frozen=True)
class Push:
    """What a `git push` command line asks for, as far as words can say."""

    dirs: tuple[str, ...] = ()  # `-C` values, in order
    redirected: bool = False  # --git-dir/--work-tree: the repository is unknown
    refspecs: tuple[str, ...] = ()
    bulk: bool = False  # --all, --branches, --mirror
    tags: bool = False
    unseen: bool = False  # an alias the scan cannot expand
    upstream: bool = False  # -c push.default=upstream: a bare push follows the upstream


def push_targets(
    argv: list[str], env_aliases: frozenset[str] = frozenset()
) -> Push | None:
    """The push `argv` asks for, or None when it is not `git ... push`.

    `env_aliases` names aliases the environment defines; the scan cannot read
    their expansion.
    """
    dirs: list[str] = []
    aliases: dict[str, str] = dict.fromkeys(env_aliases, _UNREADABLE_ALIAS)
    redirected = bulk = upstream = False
    i = 1
    while i < len(argv):
        word = argv[i]
        if word == "-C" and i + 1 < len(argv):
            dirs.append(argv[i + 1])
            i += 2
        elif word == "-c" and i + 1 < len(argv):
            key, _, value = argv[i + 1].partition("=")
            if key.lower().startswith("alias."):
                aliases[key[len("alias.") :].lower()] = value
            elif _config_pushes_many_branches(key, value):
                bulk = True
            elif key.lower() == "push.default" and value in ("upstream", "tracking"):
                upstream = True
            i += 2
        elif word == "--config-env" and i + 1 < len(argv):
            _note_config_env_alias(argv[i + 1], aliases)
            i += 2
        elif word.startswith("--config-env="):
            _note_config_env_alias(word.partition("=")[2], aliases)
            i += 1
        elif word in _GIT_REDIRECTING_OPTIONS:
            redirected = True
            i += 2
        elif word in _GIT_VALUE_OPTIONS:
            i += 2
        elif (
            word.startswith("--") and word.split("=", 1)[0] in _GIT_REDIRECTING_OPTIONS
        ):
            redirected = True
            i += 1
        elif word.startswith("-"):
            i += 1
        else:
            break
    if i >= len(argv):
        return None
    subcommand, rest = argv[i], argv[i + 1 :]
    for _ in range(_MAX_ALIAS_DEPTH):
        expansion = aliases.get(subcommand.lower())
        if expansion is None:
            break
        words = _alias_words(expansion)
        if words is None:
            return Push(tuple(dirs), redirected, unseen=True)
        if not words:
            return None
        subcommand, rest = words[0], [*words[1:], *rest]
    else:
        # More levels than any sane alias chain: a loop, or too deep to follow.
        return Push(tuple(dirs), redirected, unseen=True)
    if subcommand != "push":
        return None
    return _parse_push_arguments(rest, tuple(dirs), redirected, bulk, upstream)


def _note_config_env_alias(setting: str, aliases: dict[str, str]) -> None:
    """`--config-env=alias.<name>=<VAR>` reads the expansion from the environment."""
    key = setting.partition("=")[0].lower()
    if key.startswith("alias."):
        aliases[key[len("alias.") :]] = _UNREADABLE_ALIAS


def _alias_words(expansion: str) -> list[str] | None:
    """The words an alias expands to, or None when a shell command or a quote
    the scan cannot read hides them."""
    if expansion.startswith("!"):
        return None
    try:
        return shlex.split(expansion)
    except ValueError:
        return None


def _config_pushes_many_branches(key: str, value: str) -> bool:
    """`-c push.default=matching` and `-c remote.<n>.push=...` make a bare push
    send more than the current branch."""
    key = key.lower()
    return (key == "push.default" and value == "matching") or (
        key.startswith("remote.") and key.endswith(".push")
    )


def _parse_push_arguments(
    args: list[str],
    dirs: tuple[str, ...],
    redirected: bool,
    bulk: bool,
    upstream: bool,
) -> Push:
    positionals: list[str] = []
    tags = repo_option = False
    i = 0
    while i < len(args):
        word = args[i]
        i += 1
        if word == "--":
            positionals.extend(args[i:])
            break
        if word in _BULK_OPTIONS:
            bulk = True
        elif word == "--tags":
            tags = True
        elif word in _PUSH_VALUE_OPTIONS:
            repo_option = repo_option or word == "--repo"
            i += 1
        elif word.startswith("--repo="):
            repo_option = True
        elif not word.startswith("-"):
            positionals.append(word)
    # The first positional is the repository unless `--repo` named it.
    refspecs = positionals if repo_option else positionals[1:]
    return Push(dirs, redirected, tuple(refspecs), bulk, tags, upstream=upstream)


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
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _current_branch(probe: Probe, directory: str | None) -> str | None:
    ref = probe(directory, ["symbolic-ref", "-q", "HEAD"])
    return ref.removeprefix(_HEADS) if ref else None


def _proto_branches(probe: Probe, directory: str | None) -> list[str] | None:
    refs = probe(
        directory, ["for-each-ref", "--format=%(refname)", f"{_HEADS}{PROTO_PREFIX}"]
    )
    if refs is None:
        return None
    return [ref.removeprefix(_HEADS) for ref in refs.splitlines() if ref]


# --- messages ---------------------------------------------------------------


def _proto_message(branch: str, unseen: str = "") -> str:
    reach = (
        f", and this command is not fully visible ({unseen}) so it may push it"
        if unseen
        else ""
    )
    return (
        f"[BLOCK] proto_push_guard: {branch} is a local-only prototype branch and "
        f"must not be pushed{reach}. Run /web-prototype graduate to publish a "
        "handoff branch for review instead.\n"
    )


def _unknown_message(why: str) -> str:
    return (
        f"[BLOCK] proto_push_guard: the branch could not be checked ({why}), so "
        "this push is blocked in case it sends a local-only prototype branch. "
        "Name the branch to push, or run it where the current branch can be "
        "read.\n"
    )


# --- decision ---------------------------------------------------------------


def _resolve_dir(base: str | None, target: str) -> str | None:
    if "$" in target or "`" in target or target == "-":
        return None
    expanded = os.path.expanduser(target)
    if os.path.isabs(expanded):
        return os.path.normpath(expanded)
    return None if base is None else os.path.normpath(os.path.join(base, expanded))


def _effective_dirs(bases: list[str | None], push: Push) -> list[str | None]:
    if push.redirected:
        return [None]  # --git-dir/--work-tree: no directory names the repository
    dirs: list[str | None] = []
    for base in bases:
        directory = base
        for target in push.dirs:
            directory = _resolve_dir(directory, target)
        dirs.append(directory)
    return list(dict.fromkeys(dirs))


def _branch_block(probe: Probe, directories: list[str | None]) -> str | None:
    """Block when HEAD in any of `directories` is a prototype branch or unreadable."""
    for directory in directories:
        branch = _current_branch(probe, directory)
        if branch is None:
            return _unknown_message("the current branch could not be read")
        if is_proto_ref(branch):
            return _proto_message(branch)
    return None


def _upstream_block(probe: Probe, directories: list[str | None]) -> str | None:
    """Block when the current branch's upstream is a prototype branch."""
    if (message := _branch_block(probe, directories)) is not None:
        return message
    for directory in directories:
        branch = _current_branch(probe, directory)
        merge = probe(directory, ["config", "--get", f"branch.{branch}.merge"])
        if merge is not None and is_proto_ref(merge):
            return _proto_message(merge.removeprefix(_HEADS))
    return None


def _existing_proto_block(
    probe: Probe, directories: list[str | None], unseen: str = ""
) -> str | None:
    for directory in directories:
        branches = _proto_branches(probe, directory)
        if branches is None:
            return _unknown_message("the local prototype branches could not be listed")
        if branches:
            return _proto_message(branches[0], unseen)
    return None


def _glob_destination(source: str, destination: str, ref: str) -> str | None:
    """Where pushing the glob `source:destination` sends the local `ref`, or
    None when `source` does not match it. An empty `destination` keeps the name."""
    head, _star, tail = source.partition("*")
    for name in (ref, ref.removeprefix(_HEADS)):
        fits = len(name) >= len(head) + len(tail)
        if fits and name.startswith(head) and name.endswith(tail):
            captured = name[len(head) : len(name) - len(tail)]
            return destination.replace("*", captured, 1) if destination else name
    return None


def _glob_block(
    source: str, destination: str, probe: Probe, directories: list[str | None]
) -> str | None:
    """Block when a local ref the glob matches would land on a prototype
    branch. The remote branch need not exist: git creates it."""
    for directory in directories:
        refs = probe(directory, ["for-each-ref", "--format=%(refname)"])
        if refs is None:
            return _unknown_message("the local refs could not be listed")
        for ref in refs.splitlines():
            sent = _glob_destination(source, destination, ref)
            if sent is not None and is_proto_ref(sent):
                return _proto_message(sent.removeprefix(_HEADS))
    return None


def _refspec_block(
    spec: str, probe: Probe, directories: list[str | None]
) -> str | None:
    spec = spec.removeprefix("+")
    source, colon, destination = spec.partition(":")
    if colon and not source and not destination:
        # `:` is the matching refspec: every branch the remote also has.
        return _existing_proto_block(probe, directories)
    if colon and ("$" in destination or "`" in destination):
        return _unknown_message("a refspec destination is built by an expansion")
    if "*" in source:
        return _glob_block(source, destination if colon else "", probe, directories)
    target = destination if colon and destination else source
    if not colon and (target in ("HEAD", "@") or "@{" in target):
        # A bare name with no `:dst` pushes to the branch the name resolves to.
        if target in ("HEAD", "@"):
            return _branch_block(probe, directories)
        for directory in directories:
            resolved = probe(directory, ["rev-parse", "--symbolic-full-name", target])
            if resolved is None:
                return _unknown_message(f"{target} could not be resolved")
            if is_proto_ref(resolved):
                return _proto_message(resolved.removeprefix(_HEADS))
        return None
    if is_proto_ref(target):
        return _proto_message(target.removeprefix(_HEADS))
    return None


def _push_block(push: Push, bases: list[str | None], probe: Probe) -> str | None:
    if push.unseen:
        return _unknown_message("a git alias runs a command the scan cannot see")
    directories = _effective_dirs(bases, push)
    for spec in push.refspecs:
        if (message := _refspec_block(spec, probe, directories)) is not None:
            return message
    if push.bulk:
        return _existing_proto_block(probe, directories)
    if not push.refspecs and not push.tags:
        if push.upstream:
            return _upstream_block(probe, directories)
        return _branch_block(probe, directories)
    return None


def _cd_target(argv: list[str]) -> str:
    operands = [word for word in argv[1:] if word == "-" or not word.startswith("-")]
    return operands[0] if operands else "~"


def _runs_unseen_script(segment: bash_segments.Segment) -> bool:
    return segment.cmd == "eval" or segment.opaque_reason.startswith(
        ("the command word", "the script is built")
    )


@dataclass(frozen=True)
class _CommandEnv:
    """What the command text sets in the environment of the git it runs."""

    aliases: frozenset[str] = frozenset()
    # GIT_DIR/GIT_WORK_TREE or `env -C`: no directory names the repository.
    redirected: bool = False


def _command_env(command: str) -> _CommandEnv:
    return _CommandEnv(
        frozenset(name.lower() for name in _ENV_ALIAS_RE.findall(command)),
        _ENV_REDIRECT_RE.search(command) is not None,
    )


def _segment_block(
    segment: bash_segments.Segment,
    bases: list[str | None],
    probe: Probe,
    env: _CommandEnv,
) -> str | None:
    push = push_targets(segment.argv, env.aliases) if segment.cmd == "git" else None
    if push is not None and env.redirected:
        push = replace(push, redirected=True)
    if push is not None and (message := _push_block(push, bases, probe)) is not None:
        return message
    uncertain = segment.opaque_reason or segment.untrusted_reason
    # `push` as a word only matters where git runs it: a git segment that
    # `push_targets` read as a push, or one whose command word is hidden.
    mentions_push = push is not None or (
        bool(segment.opaque_reason) and "push" in segment.argv
    )
    if uncertain and (mentions_push or _runs_unseen_script(segment)):
        # A push the scan cannot read can only send a prototype branch that exists.
        directories = bases if push is None else _effective_dirs(bases, push)
        return _existing_proto_block(probe, directories, uncertain)
    return None


def decide(command: str, cwd: str, probe: Probe = git_probe) -> str | None:
    """The block message for `command` run in `cwd`, or None to allow it."""
    try:
        segments = bash_segments.parse(command)
    except bash_segments.Unparseable as error:
        if re.search(r"\bpush\b", command):
            return _unknown_message(f"the command could not be parsed: {error}")
        return None
    # A `cd` may sit in a subshell that ends before a later push, so a bare
    # push is checked in the starting directory and in every directory so far.
    bases: list[str | None] = [cwd]
    env = _command_env(command)
    for segment in segments:
        if segment.cmd in ("cd", "pushd") and not segment.opaque_reason:
            bases.append(_resolve_dir(bases[-1], _cd_target(segment.argv)))
        elif (message := _segment_block(segment, bases, probe, env)) is not None:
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
