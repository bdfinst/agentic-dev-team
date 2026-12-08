"""git_push_args - read what a `git push` command line asks for.

Pure parsing: words in, a `Push` out. No git, no filesystem. Used by
`proto_push_guard`.

Stdlib only.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass

GIT = "git"
PUSH = "push"
# The dashed form of `git push`, as a command word of its own.
_GIT_PUSH_COMMAND = f"{GIT}-{PUSH}"
ALIAS_PREFIX = "alias."
# An alias that starts with this runs a shell command.
SHELL_ALIAS_MARKER = "!"

_MAX_ALIAS_DEPTH = 10
# git options that take the next word as their value.
_GIT_VALUE_OPTIONS = {"--namespace", "--super-prefix", "--exec-path", "--attr-source"}
_GIT_REDIRECTING_OPTIONS = {"--git-dir", "--work-tree"}
# `git push` long options by kind, without the leading `--`. git accepts any
# unique prefix of one; `-o` is the short form of `push-option`.
_FLAG, _BULK, _TAGS, _VALUE = "flag", "bulk", "tags", "value"
_PUSH_LONG_OPTIONS = {
    **dict.fromkeys(
        (
            "verbose",
            "quiet",
            "delete",
            "follow-tags",
            "atomic",
            "force",
            "force-with-lease",
            "force-if-includes",
            "thin",
            "progress",
            "prune",
            "dry-run",
            "porcelain",
            "set-upstream",
            "verify",
            "signed",
            "ipv4",
            "ipv6",
            "help",
        ),
        _FLAG,
    ),
    # --branches is the newer spelling of --all.
    **dict.fromkeys(("all", "branches", "mirror"), _BULK),
    "tags": _TAGS,
    # These take the next word as their value (no `=`).
    **dict.fromkeys(
        ("repo", "push-option", "receive-pack", "exec", "recurse-submodules"), _VALUE
    ),
}
_PUSH_SHORT_VALUE_OPTION = "-o"
_NEGATION_PREFIX = "no-"
_FALSE_BOOLEANS = ("false", "no", "off", "0")


@dataclass(frozen=True)
class Push:
    """What a `git push` command line asks for, as far as words can say."""

    directories: tuple[str, ...] = ()  # `-C` values, in order
    is_redirected: bool = False  # --git-dir/--work-tree: the repository is unknown
    refspecs: tuple[str, ...] = ()
    is_bulk: bool = False  # --all, --branches, --mirror
    pushes_tags: bool = False
    has_unreadable_alias: bool = False  # an alias the scan cannot expand
    follows_upstream: bool = False  # -c push.default=upstream: a bare push follows it


def parse_push(
    argv: list[str], env_aliases: frozenset[str] = frozenset()
) -> Push | None:
    """The push `argv` asks for, or None when it is not `git ... push`.

    `env_aliases` names aliases the environment defines; the scan cannot read
    their expansion.
    """
    command = os.path.basename(argv[0]).lower() if argv else ""
    if command == _GIT_PUSH_COMMAND:
        return _parse_push_arguments(argv[1:], (), False, False, False)
    if command != GIT:
        return None
    directories: list[str] = []
    aliases: dict[str, str] = dict.fromkeys(env_aliases, SHELL_ALIAS_MARKER)
    is_redirected = is_bulk = follows_upstream = False
    i = 1
    while i < len(argv):
        word = argv[i]
        if word == "-C" and i + 1 < len(argv):
            directories.append(argv[i + 1])
            i += 2
        elif word == "-c" and i + 1 < len(argv):
            key, _, value = argv[i + 1].partition("=")
            if key.lower().startswith(ALIAS_PREFIX):
                aliases[key[len(ALIAS_PREFIX) :].lower()] = value
            elif _config_pushes_many_branches(key, value):
                is_bulk = True
            elif key.lower() == "push.default" and value in ("upstream", "tracking"):
                follows_upstream = True
            i += 2
        elif word == "--config-env" and i + 1 < len(argv):
            is_bulk = _note_config_env(argv[i + 1], aliases) or is_bulk
            i += 2
        elif word.startswith("--config-env="):
            is_bulk = _note_config_env(word.partition("=")[2], aliases) or is_bulk
            i += 1
        elif word in _GIT_REDIRECTING_OPTIONS:
            is_redirected = True
            i += 2
        elif word in _GIT_VALUE_OPTIONS:
            i += 2
        elif (
            word.startswith("--") and word.split("=", 1)[0] in _GIT_REDIRECTING_OPTIONS
        ):
            is_redirected = True
            i += 1
        elif word.startswith("-"):
            i += 1
        else:
            break
    if i >= len(argv):
        return None
    subcommand, rest = argv[i], argv[i + 1 :]
    for _ in range(_MAX_ALIAS_DEPTH):
        if subcommand == PUSH:
            break  # git never expands an alias that shadows a builtin
        expansion = aliases.get(subcommand.lower())
        if expansion is None:
            break
        words = _alias_words(expansion)
        if words is None:
            return Push(tuple(directories), is_redirected, has_unreadable_alias=True)
        if not words:
            return None
        subcommand, rest = words[0], [*words[1:], *rest]
    else:
        # More levels than any sane alias chain: a loop, or too deep to follow.
        return Push(tuple(directories), is_redirected, has_unreadable_alias=True)
    if subcommand != PUSH:
        return None
    return _parse_push_arguments(
        rest, tuple(directories), is_redirected, is_bulk, follows_upstream
    )


def _note_config_env(setting: str, aliases: dict[str, str]) -> bool:
    """`--config-env=<key>=<VAR>` reads the value from the environment: an alias
    the scan cannot expand, or config of unknown effect. True when the key can
    make a push send more than the current branch."""
    key = setting.partition("=")[0].lower()
    if key.startswith(ALIAS_PREFIX):
        aliases[key[len(ALIAS_PREFIX) :]] = SHELL_ALIAS_MARKER
    return _config_pushes_many_branches(key, None)


def _alias_words(expansion: str) -> list[str] | None:
    """The words an alias expands to, or None when a shell command or a quote
    the scan cannot read hides them."""
    if expansion.startswith(SHELL_ALIAS_MARKER):
        return None
    try:
        return shlex.split(expansion)
    except ValueError:
        return None


def _config_pushes_many_branches(key: str, value: str | None) -> bool:
    """`-c push.default=matching`, `-c remote.<n>.push=...` and
    `-c remote.<n>.mirror=true` make a push send more than the current branch.
    A `value` of None is unknown (the environment holds it): assume the worst."""
    key = key.lower()
    if key == "push.default":
        return value is None or value == "matching"
    if not key.startswith("remote."):
        return False
    if key.endswith(".push"):
        return True
    return key.endswith(".mirror") and (
        value is None or value.lower() not in _FALSE_BOOLEANS
    )


def _long_option_kind(name: str) -> str:
    """What the long option `--<name>` is, as git resolves it: an exact match,
    else the one option it abbreviates. A negated option takes no value. An
    ambiguous prefix is an error in git, so it names nothing; a name that
    matches no known option may be a newer bulk option, so it counts as one."""
    if name.startswith(_NEGATION_PREFIX):
        return _FLAG
    if name in _PUSH_LONG_OPTIONS:
        return _PUSH_LONG_OPTIONS[name]
    candidates = [option for option in _PUSH_LONG_OPTIONS if option.startswith(name)]
    if not candidates:
        return _BULK
    if len(candidates) == 1:
        return _PUSH_LONG_OPTIONS[candidates[0]]
    kinds = {_PUSH_LONG_OPTIONS[option] for option in candidates}
    return _BULK if _BULK in kinds else _FLAG


def _parse_push_arguments(
    args: list[str],
    directories: tuple[str, ...],
    is_redirected: bool,
    is_bulk: bool,
    follows_upstream: bool,
) -> Push:
    positionals: list[str] = []
    pushes_tags = False
    i = 0
    while i < len(args):
        word = args[i]
        i += 1
        if word == "--":
            positionals.extend(args[i:])
            break
        if word == _PUSH_SHORT_VALUE_OPTION:
            i += 1
        elif word.startswith("--"):
            name, equals, _value = word[2:].partition("=")
            kind = _long_option_kind(name)
            is_bulk = is_bulk or kind == _BULK
            pushes_tags = pushes_tags or kind == _TAGS
            if kind == _VALUE and not equals:
                i += 1
        elif not word.startswith("-"):
            positionals.append(word)
    # The first positional is the repository, even when `--repo` names one:
    # git-push(1) gives the argument precedence over the option.
    refspecs = positionals[1:]
    return Push(
        directories,
        is_redirected,
        tuple(refspecs),
        is_bulk,
        pushes_tags,
        follows_upstream=follows_upstream,
    )
