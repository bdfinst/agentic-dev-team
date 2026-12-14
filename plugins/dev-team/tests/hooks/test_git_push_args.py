"""Unit tests for hooks/lib/git_push_args.py."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(0, str(_REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"))

from git_push_args import (
    UNREADABLE_ALIAS,
    UNREADABLE_ALIAS_CHAIN,
    UNREADABLE_UPSTREAM,
    Push,
    command_name,
    git_subcommand,
    is_push_config_key,
    parse_push,
)


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["git", "status"], None),
        (["git", "push"], Push()),
        (["git", "push", "fork", "a", "b"], Push(refspecs=("a", "b"))),
        (["git", "push", "-u", "fork", "a"], Push(refspecs=("a",))),
        # A positional repository takes precedence over --repo.
        (["git", "push", "--repo=r", "a"], Push()),
        (["git", "push", "--repo", "r", "a", "b"], Push(refspecs=("b",))),
        (["git", "push", "--repo=r"], Push()),
        (["git", "push", "-o", "ci.skip", "fork", "a"], Push(refspecs=("a",))),
        (["git", "push", "--all", "fork"], Push(is_bulk=True)),
        (["git", "push", "--tags"], Push(pushes_tags=True)),
        (["git", "-c", "push.default=matching", "push"], Push(is_bulk=True)),
        (["git", "push", "fork", "--", "-x"], Push(refspecs=("-x",))),
        (["git", "-C", "d", "push"], Push(directories=("d",))),
        (["git", "--git-dir=d", "push"], Push(is_redirected=True)),
        (["git", "--git-dir", "d", "push"], Push(is_redirected=True)),
        (["git", "--work-tree", "d", "push"], Push(is_redirected=True)),
        (["git", "--work-tree=d", "push"], Push(is_redirected=True)),
    ],
)
def test_parse_push_reads_the_push_a_command_line_asks_for(
    argv: list[str], expected: Push | None
) -> None:
    assert parse_push(argv) == expected


@pytest.mark.parametrize(
    ("argv", "env_aliases", "expected"),
    [
        (
            ["git", "-c", "alias.a=p", "-c", "alias.p=push", "a", "fork", "x"],
            frozenset(),
            Push(refspecs=("x",)),
        ),
        (
            ["git", "-c", "alias.p=push", "P", "fork", "x"],
            frozenset(),
            Push(refspecs=("x",)),
        ),
        (
            ["git", "--config-env=alias.p=V", "p", "fork", "x"],
            frozenset(),
            Push(unreadable_reason=UNREADABLE_ALIAS),
        ),
        (
            ["git", "p", "fork", "x"],
            frozenset({"p"}),
            Push(unreadable_reason=UNREADABLE_ALIAS),
        ),
        (["git", "p", "fork", "x"], frozenset(), None),
        # An empty alias expands to nothing.
        (["git", "-c", "alias.p=", "p"], frozenset(), None),
        # An alias loop is deeper than any sane chain: unreadable.
        (
            ["git", "-c", "alias.a=b", "-c", "alias.b=a", "a"],
            frozenset(),
            Push(unreadable_reason=UNREADABLE_ALIAS_CHAIN),
        ),
    ],
)
def test_parse_push_expands_aliases_the_command_line_defines(
    argv: list[str], env_aliases: frozenset[str], expected: Push | None
) -> None:
    assert parse_push(argv, env_aliases) == expected


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        # git does not expand an alias that shadows a builtin.
        (
            ["git", "-c", "alias.push=status", "push", "fork", "a"],
            Push(refspecs=("a",)),
        ),
        (["git", "-c", "alias.push=!true", "push", "fork", "a"], Push(refspecs=("a",))),
        (
            ["git", "push", "--recurse-submodules", "on-demand", "fork", "a"],
            Push(refspecs=("a",)),
        ),
        (
            ["git", "push", "--recurse-submodules=check", "fork", "a"],
            Push(refspecs=("a",)),
        ),
        (
            ["git", "push", "--no-recurse-submodules", "fork", "a"],
            Push(refspecs=("a",)),
        ),
        (["git", "--attr-source", "HEAD", "push", "fork", "a"], Push(refspecs=("a",))),
        (["git", "--attr-source=HEAD", "push", "fork", "a"], Push(refspecs=("a",))),
        (["git", "--namespace", "n", "push", "fork", "a"], Push(refspecs=("a",))),
        (["git", "--exec-path", "p", "push", "fork", "a"], Push(refspecs=("a",))),
        (["git", "--super-prefix", "p", "push", "fork", "a"], Push(refspecs=("a",))),
    ],
)
def test_parse_push_skips_the_value_of_an_option_that_takes_one(
    argv: list[str], expected: Push
) -> None:
    assert parse_push(argv) == expected


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["git", "-c", "remote.fork.mirror=true", "push", "fork"], Push(is_bulk=True)),
        (["git", "-c", "remote.fork.mirror", "push", "fork"], Push(is_bulk=True)),
        (["git", "-c", "Remote.Fork.Mirror=yes", "push", "fork"], Push(is_bulk=True)),
        (["git", "-c", "remote.fork.mirror=false", "push", "fork"], Push()),
        (
            ["git", "--config-env=remote.fork.mirror=V", "push", "fork"],
            Push(is_bulk=True),
        ),
        (
            ["git", "--config-env", "remote.fork.push=V", "push", "fork"],
            Push(is_bulk=True),
        ),
        (["git", "--config-env=push.default=V", "push", "fork"], Push(is_bulk=True)),
        # A refspec set for the remote is kept so its destination can be checked.
        (
            ["git", "-c", "remote.origin.push=HEAD:proto/login", "push"],
            Push(is_bulk=True, config_refspecs=("HEAD:proto/login",)),
        ),
    ],
)
def test_parse_push_reads_config_that_turns_a_push_into_a_mirror_push(
    argv: list[str], expected: Push
) -> None:
    assert parse_push(argv) == expected


@pytest.mark.parametrize(
    ("option", "expected"),
    [
        # Unique prefixes of the bulk options.
        ("--mirr", Push(is_bulk=True)),
        ("--al", Push(is_bulk=True)),
        ("--bra", Push(is_bulk=True)),
        ("--tag", Push(pushes_tags=True)),
        # An option the scan does not know may be a newer bulk option.
        ("--frobnicate", Push(is_bulk=True)),
        # Ambiguous: git refuses it, so it names nothing.
        ("--rec", Push()),
        ("--re", Push()),
        # Known flags, negated flags and flags with an attached value.
        ("--no-verify", Push()),
        ("--force-with-lease=main", Push()),
        ("--set-upstream", Push()),
    ],
)
def test_parse_push_reads_an_abbreviated_long_option(
    option: str, expected: Push
) -> None:
    assert parse_push(["git", "push", option, "fork"]) == expected


@pytest.mark.parametrize(
    "option",
    ["--recurse", "--recurse-sub", "--push-o", "--push-option", "--rece", "--exe"],
)
def test_parse_push_skips_the_value_of_an_abbreviated_value_option(option: str) -> None:
    assert parse_push(["git", "push", option, "v", "fork", "a"]) == Push(
        refspecs=("a",)
    )


@pytest.mark.parametrize(
    "argv",
    [
        ["GIT", "push", "fork", "a"],
        ["Git", "push", "fork", "a"],
        ["/usr/bin/GIT", "push", "fork", "a"],
        ["git-push", "fork", "a"],
        ["/usr/lib/git-core/git-push", "fork", "a"],
        ["GIT-PUSH", "fork", "a"],
    ],
)
def test_parse_push_reads_the_command_word_case_insensitively(argv: list[str]) -> None:
    assert parse_push(argv) == Push(refspecs=("a",))


@pytest.mark.parametrize(
    "argv",
    [
        ["git.exe", "push", "fork", "a"],
        ["GIT.EXE", "push", "fork", "a"],
        ["C:/Git/bin/git.exe", "push", "fork", "a"],
        ["git-push.exe", "fork", "a"],
    ],
)
def test_parse_push_reads_a_command_word_with_an_exe_suffix(argv: list[str]) -> None:
    assert parse_push(argv) == Push(refspecs=("a",))


@pytest.mark.parametrize(
    ("word", "name"),
    [
        ("git", "git"),
        ("/usr/bin/GIT", "git"),
        ("Git.EXE", "git"),
        ("=git", "git"),
        ("=GIT.EXE", "git"),
        ("git-push.exe", "git-push"),
        ("xcrun", "xcrun"),
        ("gitk", "gitk"),
    ],
)
def test_command_name_is_the_lowercased_basename_without_exe(
    word: str, name: str
) -> None:
    assert command_name(word) == name


@pytest.mark.parametrize("argv", [[], ["xcrun", "git", "push"], ["git-status", "x"]])
def test_parse_push_ignores_a_command_word_that_is_not_git(argv: list[str]) -> None:
    assert parse_push(argv) is None


@pytest.mark.parametrize(
    "argv",
    [
        ["git", "push", "-fo", "ci.skip", "fork", "a"],
        ["git", "push", "-uo", "ci.skip", "fork", "a"],
        ["git", "push", "-o", "ci.skip", "fork", "a"],
        ["git", "push", "-ofoo", "fork", "a"],
        ["git", "push", "-fofoo", "fork", "a"],
        ["git", "push", "-u", "-fo", "ci.skip", "fork", "a"],
    ],
)
def test_parse_push_takes_the_value_of_a_push_option_in_a_short_cluster(
    argv: list[str],
) -> None:
    assert parse_push(argv) == Push(refspecs=("a",))


def test_parse_push_does_not_take_a_value_after_a_cluster_without_a_trailing_o() -> (
    None
):
    assert parse_push(["git", "push", "-fu", "fork", "a"]) == Push(refspecs=("a",))


@pytest.mark.parametrize(
    "argv",
    [
        ["git", "-c", "alias.p=-C ../x push", "p", "fork", "a"],
        ["git", "-c", "alias.p=--git-dir=x push", "p", "fork", "a"],
        ["git", "-c", "alias.p=-c alias.q=push q", "p", "fork", "a"],
    ],
)
def test_parse_push_cannot_read_an_alias_that_starts_with_an_option(
    argv: list[str],
) -> None:
    assert parse_push(argv) == Push(unreadable_reason=UNREADABLE_ALIAS)


@pytest.mark.parametrize(
    "argv",
    [
        [
            "git",
            "-c",
            "push.default=upstream",
            "-c",
            "branch.x.merge=refs/heads/proto/a",
            "push",
        ],
        ["git", "-c", "branch.x.merge=r", "-c", "push.default=tracking", "push"],
        [
            "git",
            "-c",
            "push.default=upstream",
            "--config-env=branch.x.merge=V",
            "push",
        ],
    ],
)
def test_parse_push_cannot_read_an_upstream_set_on_the_command_line(
    argv: list[str],
) -> None:
    assert parse_push(argv) == Push(unreadable_reason=UNREADABLE_UPSTREAM)


def test_parse_push_reads_a_branch_override_that_no_push_follows() -> None:
    argv = ["git", "-c", "branch.x.merge=r", "push", "fork", "a"]

    assert parse_push(argv) == Push(refspecs=("a",))


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["git", "p", "fork", "a"], Push(may_be_alias=True)),
        (["git", "-C", "d", "p"], Push(("d",), may_be_alias=True)),
        (["git", "bisect", "start"], None),
        (["git", "format-patch", "-1"], None),
        (["git", "check-ignore", "x"], None),
        (["git", "push", "fork", "a"], Push(refspecs=("a",))),
        (["git", "status"], None),
        (["git", "Status"], None),
        (["git", "-c", "alias.p=status", "p"], None),
        (["git"], None),
    ],
)
def test_parse_push_reads_an_unknown_subcommand_as_a_possible_alias_when_config_is_set(
    argv: list[str], expected: Push | None
) -> None:
    assert parse_push(argv, config_set=True) == expected


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (
            ["git", "-c", "include.path=x.cfg", "p"],
            Push(may_be_alias=True, sets_config=True),
        ),
        (
            ["git", "-c", "includeIf.gitdir:/x/.path=y", "p"],
            Push(may_be_alias=True, sets_config=True),
        ),
        (
            ["git", "--config-env=include.path=V", "p"],
            Push(may_be_alias=True, sets_config=True),
        ),
        (["git", "-c", "include.path=x.cfg", "status"], None),
        (
            ["git", "-c", "include.path=x.cfg", "push", "fork", "a"],
            Push(refspecs=("a",), sets_config=True),
        ),
        (["git", "-c", "include.x=y", "p"], None),
    ],
)
def test_parse_push_reads_an_included_config_file_as_config_the_scan_cannot_read(
    argv: list[str], expected: Push | None
) -> None:
    assert parse_push(argv) == expected


def test_parse_push_leaves_an_unknown_subcommand_alone_when_no_config_is_set() -> None:
    assert parse_push(["git", "p", "fork", "a"]) is None


@pytest.mark.parametrize(
    ("argv", "subcommand"),
    [
        (["git", "status"], "status"),
        (["git", "-C", "d", "-c", "a.b=c", "Config", "k"], "config"),
        (["git", "--git-dir=x", "remote", "add"], "remote"),
        (["GIT.EXE", "--attr-source", "HEAD", "log"], "log"),
        (["git"], None),
        (["xcrun", "git", "status"], None),
        ([], None),
    ],
)
def test_git_subcommand_is_the_first_word_after_git_options(
    argv: list[str], subcommand: str | None
) -> None:
    assert git_subcommand(argv) == subcommand


@pytest.mark.parametrize(
    "key",
    [
        "alias.p",
        "Alias.P",
        "push.default",
        "push.followTags",
        "remote.fork.push",
        "remote.fork.mirror",
        "remote.pushDefault",
        "branch.main.merge",
        "branch.feature/x.remote",
        "branch.x.pushRemote",
        "include.path",
        "includeIf.gitdir:/x/.path",
    ],
)
def test_a_push_config_key_is_one_that_changes_or_hides_what_a_push_sends(
    key: str,
) -> None:
    assert is_push_config_key(key)


@pytest.mark.parametrize(
    "key",
    ["user.name", "remote.fork.url", "branch.main.description", "core.editor", "push"],
)
def test_a_config_key_that_cannot_change_a_push_is_not_a_push_config_key(
    key: str,
) -> None:
    assert not is_push_config_key(key)
