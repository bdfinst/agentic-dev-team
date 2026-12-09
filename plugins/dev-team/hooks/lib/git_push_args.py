"""git_push_args - read what a `git push` command line asks for.

Pure parsing: words in, a `Push` out. No git, no filesystem. Used by
`proto_push_guard`.

Stdlib only.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field, replace

GIT = "git"
PUSH = "push"
# The dashed form of `git push`, as a command word of its own.
GIT_PUSH = f"{GIT}-{PUSH}"
ALIAS_PREFIX = "alias."
# An alias that starts with this runs a shell command.
SHELL_ALIAS_MARKER = "!"
# Why a push cannot be read, for `Push.unreadable_reason`.
UNREADABLE_ALIAS = "a git alias runs a command the scan cannot see"
UNREADABLE_ALIAS_CHAIN = "a git alias chain is too deep to follow"
UNREADABLE_UPSTREAM = "the upstream a bare push follows is set in this command"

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
# `-o` takes a value; in a cluster (`-fo VAL`) only a trailing one takes the next word.
_PUSH_SHORT_VALUE_OPTION = "o"
_NEGATION_PREFIX = "no-"
_FALSE_BOOLEANS = ("false", "no", "off", "0")
# Config keys a push reads or an expansion can hide: the alias table, push
# behaviour, remote selection and refspecs, tracking, and included files.
_PUSH_CONFIG_KEY_RE = re.compile(
    r"alias\..+|push\..+|include(?:if)?\..+|remote\.pushdefault"
    r"|remote\..+\.(?:push|mirror)|branch\..+\.(?:merge|remote|pushremote)",
    re.IGNORECASE,
)
# Config keys that pull in another file, whose content the scan cannot read.
_INCLUDE_KEY_RE = re.compile(r"include(?:if)?\..*path", re.IGNORECASE)
# Git builtins that never run a push, so config set in the same command cannot
# make them one. An alias that shadows a builtin is never expanded.
_NON_PUSH_BUILTINS = frozenset(
    {
        "status", "log", "diff", "fetch", "config", "remote", "add", "commit",
        "checkout", "switch", "branch", "rev-parse", "show", "pull", "merge",
        "rebase", "stash", "reset", "restore", "clone", "init", "tag",
        "worktree", "cherry-pick", "revert", "mv", "rm", "grep", "blame",
        "describe", "ls-files", "ls-remote", "rev-list", "shortlog", "clean",
        "reflog", "show-ref", "symbolic-ref", "for-each-ref", "cat-file",
        "submodule", "help", "version", "bisect", "gc", "am", "apply", "notes",
        "cherry", "format-patch", "update-ref", "merge-base", "sparse-checkout",
        "maintenance", "range-diff", "archive", "bundle", "fsck", "prune",
        "repack", "hash-object", "check-ignore",
    }
)  # fmt: skip


@dataclass(frozen=True)
class Push:
    """What a `git push` command line asks for, as far as words can say."""

    directories: tuple[str, ...] = ()  # `-C` values, in order
    is_redirected: bool = False  # --git-dir/--work-tree: the repository is unknown
    refspecs: tuple[str, ...] = ()
    is_bulk: bool = False  # --all, --branches, --mirror
    pushes_tags: bool = False
    # Why the push cannot be read (an alias, an upstream set on the command
    # line); empty when it can.
    unreadable_reason: str = ""
    follows_upstream: bool = False  # -c push.default=upstream: a bare push follows it
    # Config set on the command line may make an unknown subcommand an alias for
    # a push; the scan cannot tell which.
    may_be_alias: bool = False
    # `-c include.path=...`: an included file the scan cannot read sets config.
    sets_config: bool = False
    # `-c remote.<n>.push=<refspec>` values: a push to that remote sends them.
    config_refspecs: tuple[str, ...] = ()


def command_name(word: str) -> str:
    """The name a command word runs as: its basename, lowercased, without a
    Windows `.exe` suffix or a zsh `=` prefix (`/usr/bin/GIT.EXE` and `=git` are
    `git`)."""
    return os.path.basename(word).lower().removesuffix(".exe").removeprefix("=")


def is_push_config_key(key: str) -> bool:
    """True for a config key that changes what a push sends or where it goes, or
    can hide such a setting (an alias, an included file)."""
    return _PUSH_CONFIG_KEY_RE.fullmatch(key) is not None


@dataclass
class _GitHead:
    """What the words between `git` and its subcommand set."""

    index: int = 1  # where the subcommand is in `argv`
    directories: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    is_redirected: bool = False
    is_bulk: bool = False
    follows_upstream: bool = False
    overrides_branch: bool = False  # `-c branch.<n>.<key>=...`
    config_refspecs: list[str] = field(default_factory=list)  # `-c remote.<n>.push=`
    includes_config: bool = False  # `-c include.path=...`


def _read_git_head(argv: list[str], env_aliases: frozenset[str]) -> _GitHead:
    head = _GitHead(aliases=dict.fromkeys(env_aliases, SHELL_ALIAS_MARKER))
    i = 1
    while i < len(argv):
        word = argv[i]
        if word == "-C" and i + 1 < len(argv):
            head.directories.append(argv[i + 1])
            i += 2
        elif word == "-c" and i + 1 < len(argv):
            key, _, value = argv[i + 1].partition("=")
            head.overrides_branch = head.overrides_branch or _is_branch_key(key)
            head.includes_config = head.includes_config or _is_include_key(key)
            if key.lower().startswith(ALIAS_PREFIX):
                head.aliases[key[len(ALIAS_PREFIX) :].lower()] = value
            elif _config_pushes_many_branches(key, value):
                head.is_bulk = True
                if _is_remote_push_key(key):
                    head.config_refspecs.append(value)
            elif key.lower() == "push.default" and value in ("upstream", "tracking"):
                head.follows_upstream = True
            i += 2
        elif word == "--config-env" and i + 1 < len(argv):
            _apply_config_env(argv[i + 1], head)
            i += 2
        elif word.startswith("--config-env="):
            _apply_config_env(word.partition("=")[2], head)
            i += 1
        elif word in _GIT_REDIRECTING_OPTIONS:
            head.is_redirected = True
            i += 2
        elif word in _GIT_VALUE_OPTIONS:
            i += 2
        elif (
            word.startswith("--") and word.split("=", 1)[0] in _GIT_REDIRECTING_OPTIONS
        ):
            head.is_redirected = True
            i += 1
        elif word.startswith("-"):
            i += 1
        else:
            break
    head.index = i
    return head


def git_subcommand(argv: list[str]) -> str | None:
    """The lowercased subcommand of `git ...` as written (an alias is not
    expanded), or None when `argv` is not a git command line."""
    if not argv or command_name(argv[0]) != GIT:
        return None
    index = _read_git_head(argv, frozenset()).index
    return argv[index].lower() if index < len(argv) else None


def parse_push(
    argv: list[str],
    env_aliases: frozenset[str] = frozenset(),
    config_set: bool = False,
) -> Push | None:
    """The push `argv` asks for, or None when it is not `git ... push`.

    `env_aliases` names aliases the environment defines; the scan cannot read
    their expansion. `config_set` says the same command sets git configuration
    the scan cannot read: a subcommand that is neither `push` nor a known
    non-push builtin may then be an alias for a push.
    """
    command = command_name(argv[0]) if argv else ""
    if command == GIT_PUSH:
        return _parse_push_arguments(argv[1:], (), False, False, False)
    if command != GIT:
        return None
    head = _read_git_head(argv, env_aliases)
    directories, is_redirected = tuple(head.directories), head.is_redirected
    config_set = config_set or head.includes_config
    if head.index >= len(argv):
        return None
    subcommand, rest = argv[head.index], argv[head.index + 1 :]
    for _ in range(_MAX_ALIAS_DEPTH):
        if subcommand == PUSH:
            break  # git never expands an alias that shadows a builtin
        expansion = head.aliases.get(subcommand.lower())
        if expansion is None:
            break
        words = _alias_words(expansion)
        if words is None:
            return Push(directories, is_redirected, unreadable_reason=UNREADABLE_ALIAS)
        if not words:
            return None
        subcommand, rest = words[0], [*words[1:], *rest]
    else:
        # More levels than any sane alias chain: a loop, or too deep to follow.
        return Push(
            directories, is_redirected, unreadable_reason=UNREADABLE_ALIAS_CHAIN
        )
    if subcommand != PUSH:
        if config_set and subcommand.lower() not in _NON_PUSH_BUILTINS:
            return Push(
                directories,
                is_redirected,
                may_be_alias=True,
                sets_config=head.includes_config,
            )
        return None
    if head.follows_upstream and head.overrides_branch:
        # The upstream the push follows is set on the command line: unreadable.
        return Push(directories, is_redirected, unreadable_reason=UNREADABLE_UPSTREAM)
    push = _parse_push_arguments(
        rest, directories, is_redirected, head.is_bulk, head.follows_upstream
    )
    return replace(
        push,
        sets_config=head.includes_config,
        config_refspecs=tuple(head.config_refspecs),
    )


def _is_branch_key(key: str) -> bool:
    return key.lower().startswith("branch.")


def _is_remote_push_key(key: str) -> bool:
    key = key.lower()
    return key.startswith("remote.") and key.endswith(".push")


def _is_include_key(key: str) -> bool:
    return _INCLUDE_KEY_RE.fullmatch(key) is not None


def _apply_config_env(setting: str, head: _GitHead) -> None:
    """`--config-env=<key>=<VAR>` reads the value from the environment: an alias
    the scan cannot expand, or config of unknown effect. Records what the key
    can do to a push."""
    key = setting.partition("=")[0].lower()
    if key.startswith(ALIAS_PREFIX):
        head.aliases[key[len(ALIAS_PREFIX) :]] = SHELL_ALIAS_MARKER
    head.overrides_branch = head.overrides_branch or _is_branch_key(key)
    head.includes_config = head.includes_config or _is_include_key(key)
    head.is_bulk = _config_pushes_many_branches(key, None) or head.is_bulk


def _alias_words(expansion: str) -> list[str] | None:
    """The words an alias expands to, or None when a shell command, a leading
    option or a quote the scan cannot read hides them."""
    if expansion.startswith(SHELL_ALIAS_MARKER):
        return None
    try:
        words = shlex.split(expansion)
    except ValueError:
        return None
    # An alias that starts with an option (`-C dir push`) changes the git
    # invocation itself, which the scan does not follow.
    return None if words and words[0].startswith("-") else words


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


def _short_cluster_values(word: str) -> int:
    """How many following words the short options in `word` take as values: `-o`
    takes the next word unless text follows it in the cluster (`-ofoo`)."""
    flags = word[1:]
    at = flags.find(_PUSH_SHORT_VALUE_OPTION)
    return 1 if at != -1 and at == len(flags) - 1 else 0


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
        if word.startswith("-") and not word.startswith("--"):
            i += _short_cluster_values(word)
        elif word.startswith("--"):
            name, equals, _value = word[2:].partition("=")
            kind = _long_option_kind(name)
            is_bulk = is_bulk or kind == _BULK
            pushes_tags = pushes_tags or kind == _TAGS
            if kind == _VALUE and not equals:
                i += 1
        else:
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
