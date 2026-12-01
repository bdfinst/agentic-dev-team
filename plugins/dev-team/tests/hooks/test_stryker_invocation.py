"""Unit tests for hooks/lib/stryker_invocation.py (#2185).

The shared predicate both C# mutation gates use to decide "does this command
actually RUN Stryker.NET" — parsed, not scanned, so a mention of the tool
name in a --body/grep/echo/comment argument is never mistaken for an
invocation.
"""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
sys.path.insert(0, str(_LIB))

import stryker_invocation as si

from tests.hooks import command_corpus as corpus


@pytest.mark.parametrize("cmd", corpus.STRYKER_REAL_INVOCATIONS)
def test_matches_real_invocations(cmd: str) -> None:
    assert si.is_stryker_invocation(cmd) is True


@pytest.mark.parametrize(
    "cmd",
    corpus.STRYKER_SPLIT_NAME_FORMS + corpus.STRYKER_SPLIT_NAME_IN_CONTEXT_FORMS,
)
def test_matches_a_tool_name_split_by_quotes_or_backslash(cmd: str) -> None:
    assert si.is_stryker_invocation(cmd) is True


@pytest.mark.parametrize("cmd", corpus.STRYKER_UNSTRIPPED_HEREDOC_FORMS)
def test_reads_a_heredoc_body_it_does_not_strip(cmd: str) -> None:
    assert si.is_stryker_invocation(cmd) is True


@pytest.mark.parametrize("cmd", corpus.STRYKER_NON_INVOCATIONS)
def test_ignores_non_invocations(cmd: str) -> None:
    assert si.is_stryker_invocation(cmd) is False


def test_heredoc_body_mentioning_tool_name_does_not_trigger() -> None:
    assert si.is_stryker_invocation(corpus.STRYKER_HEREDOC_MENTION) is False


def test_unbalanced_quotes_fail_closed_to_permissive_scan() -> None:
    # shlex can't tokenize this (unterminated quote) — fall back to the old
    # permissive regex, which still finds the real invocation, rather than
    # silently letting a malformed command through unblocked.
    assert si.is_stryker_invocation(corpus.STRYKER_UNCLOSED_QUOTE) is True


def test_unbalanced_quotes_without_the_tool_name_still_pass() -> None:
    assert si.is_stryker_invocation(corpus.STRYKER_UNCLOSED_QUOTE_WITHOUT_TOOL) is False
