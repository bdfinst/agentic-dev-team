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
        (["git", "push", "--repo=r", "a"], Push(refspecs=("a",))),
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
