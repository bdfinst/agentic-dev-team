"""Unit tests for hooks/lib/git_push_args.py."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(0, str(_REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"))

from git_push_args import Push, parse_push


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
            Push(has_unreadable_alias=True),
        ),
        (["git", "p", "fork", "x"], frozenset({"p"}), Push(has_unreadable_alias=True)),
        (["git", "p", "fork", "x"], frozenset(), None),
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


@pytest.mark.parametrize("argv", [[], ["xcrun", "git", "push"], ["git-status", "x"]])
def test_parse_push_ignores_a_command_word_that_is_not_git(argv: list[str]) -> None:
    assert parse_push(argv) is None
