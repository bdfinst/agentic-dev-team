"""Unit tests for hooks/lib/pre_commit_detect.py (#576 / #572 Cluster B).

Byte-parity with hooks/lib/pre-commit-detect.sh — the .sh's
`_is_git_commit_invocation` is the whole exported surface.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_HOOKS_LIB = Path(__file__).resolve().parents[2] / "hooks" / "lib"
if str(_HOOKS_LIB) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB))

import pre_commit_detect as detect  # type: ignore[import-not-found]

from tests.hooks import command_corpus as corpus


@pytest.mark.parametrize("cmd", corpus.COMMIT_BASIC_FORMS)
def test_detects_git_commit(cmd: str) -> None:
    assert detect.is_git_commit_invocation(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_NON_GATES)
def test_rejects_non_gates(cmd: str) -> None:
    assert detect.is_git_commit_invocation(cmd) is False


def test_no_verify_bypass_substring_matches_sh() -> None:
    """--no-verify is the documented bypass; parity with the .sh requires
    substring match — `--no-verify` inside `--no-verifying` also bypasses.
    A future author who wants word-boundary bypass should update both
    implementations together (this port owes byte-parity, not opinions)."""
    assert detect.is_git_commit_invocation(corpus.COMMIT_NO_VERIFY) is False
    # Substring match — matches the .sh's plain grep behavior.
    assert detect.is_git_commit_invocation(corpus.COMMIT_NO_VERIFY_SUBSTRING) is False


# --- #709: bare `-n` parity with `--no-verify` -----------------------------


@pytest.mark.parametrize("cmd", corpus.COMMIT_BARE_N_FORMS)
def test_bare_n_is_a_bypass_like_no_verify(cmd: str) -> None:
    assert detect.is_git_commit_invocation(cmd) is False
    assert detect.has_bypass_flag(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_NON_BARE_N_FORMS)
def test_non_bare_n_is_not_a_bypass(cmd: str) -> None:
    assert detect.has_bypass_flag(cmd) is False


def test_is_git_commit_command_ignores_bypass_flags() -> None:
    """Unlike is_git_commit_invocation, is_git_commit_command answers
    "is this a git commit at all" regardless of any bypass flag — callers
    that need to react to bypassed commits (rather than silently ignore
    them) use this plus has_bypass_flag."""
    assert detect.is_git_commit_command(corpus.COMMIT_NO_VERIFY_WITH_MESSAGE) is True
    assert detect.is_git_commit_command(corpus.COMMIT_BARE_N_WITH_MESSAGE) is True
    assert detect.is_git_commit_command(corpus.COMMIT_STATUS) is False


def test_bypass_flag_name() -> None:
    assert detect.bypass_flag_name(corpus.COMMIT_WITH_MESSAGE) is None
    assert detect.bypass_flag_name(corpus.COMMIT_BARE_N_WITH_MESSAGE) == "-n"
    assert (
        detect.bypass_flag_name(corpus.COMMIT_NO_VERIFY_WITH_MESSAGE) == "--no-verify"
    )
    # Both present — --no-verify preferred.
    assert detect.bypass_flag_name(corpus.COMMIT_BOTH_BYPASS_FLAGS) == "--no-verify"


# --- independent security-review finding (#1761/#1762/#1763 Slice 3 build):
# equivalent commit invocations that used to skip the gate with zero trace.


@pytest.mark.parametrize("cmd", corpus.COMMIT_EQUIVALENT_FORMS)
def test_detects_equivalent_commit_invocations(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


def test_still_rejects_non_gates_with_widened_detection() -> None:
    # Widened detection must not regress the original negatives.
    assert detect.is_git_commit_command(corpus.COMMIT_ECHOED) is False
    assert detect.is_git_commit_command(corpus.COMMIT_STATUS) is False
    assert detect.is_git_commit_command(corpus.COMMIT_LONGER_SUBCOMMAND) is False
    assert detect.is_git_commit_command(corpus.COMMIT_PIPX) is False


# --- Quoting and wrapper evasion forms, closed by shlex-tokenizing each
# segment instead of regex-matching raw text.


@pytest.mark.parametrize("cmd", corpus.COMMIT_QUOTING_AND_WRAPPER_FORMS)
def test_detects_quoting_and_wrapper_evasion_forms(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_QUOTED_MENTIONS)
def test_quoted_mentions_outside_a_shell_c_wrapper_are_not_flagged(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is False


# --- Quoted separators inside an option value, clustered shell flags, and
# wrapper options. Detection tokenizes each line once, quote-aware, and splits
# on separator tokens rather than raw characters.


@pytest.mark.parametrize("cmd", corpus.COMMIT_QUOTED_VALUE_AND_SHELL_FLAG_FORMS)
def test_detects_quoted_option_values_shell_flags_and_wrapper_options(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_QUOTED_SEPARATOR_AND_PIPEFAIL_NEGATIVES)
def test_quoted_separator_mention_and_pipefail_wrapper_are_not_detected(
    cmd: str,
) -> None:
    assert detect.is_git_commit_command(cmd) is False


def test_extract_shell_dash_c_bodies_recurses_into_multiline_nested_command() -> None:
    """A `bash -c` argument that itself contains multiple newline-separated
    commands must still be scanned line-by-line for a nested commit."""
    assert detect.is_git_commit_command(corpus.COMMIT_MULTILINE_SHELL_C) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_VALUE_TAKING_OPTION_FORMS)
def test_detects_commits_with_value_taking_global_options(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


def test_decoy_redirect_segment_still_detected_as_a_commit() -> None:
    """Pin that every matching segment in a multi-segment command must still be found,
    not just the first."""
    assert detect.is_git_commit_command(corpus.COMMIT_DECOY_THEN_REAL) is True


# --- Comments, separators glued to punctuation, path-qualified interpreters,
# nested shells, and multi-line quoted values.


@pytest.mark.parametrize("cmd", corpus.COMMIT_SEPARATOR_AND_PATH_QUALIFIED_FORMS)
def test_detects_glued_separators_and_path_qualified_commands(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


def test_multiline_quoted_message_with_leading_semicolon_still_detected() -> None:
    """A per-line pre-split would break exactly this shape: a
    semicolon on the SAME physical line as the start of a multi-line
    quoted `-m` message made that line fail to tokenize (unbalanced
    quote), and the naive-split fallback then lost the semicolon as a
    recognized separator token entirely."""
    assert detect.is_git_commit_command(corpus.COMMIT_MULTILINE_MESSAGE) is True


def test_pipefail_before_shell_c_is_a_disclosed_gap() -> None:
    # `-o pipefail` (a separate-value option) before `-c` remains a
    # disclosed gap — pinned as documented current behavior, not asserted
    # as correct, so a future change to it is a deliberate decision.
    assert detect.is_git_commit_command(corpus.COMMIT_PIPEFAIL_SHELL_C) is False


# --- Line continuations and further wrappers. Redirection before the command
# word, command substitution, and `env -S` are disclosed gaps.


@pytest.mark.parametrize("cmd", corpus.COMMIT_LINE_CONTINUATION_AND_WRAPPER_FORMS)
def test_detects_line_continuations_and_extra_wrappers(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


def test_line_continuation_does_not_break_a_real_escaped_character() -> None:
    """The line-continuation fix must not regress ordinary backslash-
    escaping of a non-newline character."""
    assert detect.is_git_commit_command(corpus.COMMIT_ESCAPED_COMMAND_WORD) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_UNDETECTED_FORMS)
def test_known_undetected_forms_are_not_detected(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is False


# --- Wrapper options that take a value, and options with an empty attached
# value that must not swallow `commit`.


@pytest.mark.parametrize("cmd", corpus.COMMIT_WRAPPER_OPTION_FORMS)
def test_detects_wrapper_option_forms(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_EMPTY_ATTACHED_VALUE_FORMS)
def test_empty_attached_value_does_not_swallow_commit(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_SPLIT_COMMAND_WORD_FORMS)
def test_command_word_split_by_quotes_or_backslash_is_detected(cmd: str) -> None:
    assert detect.is_git_commit_invocation(cmd) is True
