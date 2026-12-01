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


# --- #1801 second round: correctness-review + security-review both FAILED
# the first (regex-only) attempt at the widening above. These pin the
# specific adversarial forms that attempt confirmed as false negatives, now
# closed by shlex-tokenizing each segment instead of regex-matching raw text.


@pytest.mark.parametrize("cmd", corpus.COMMIT_QUOTING_AND_WRAPPER_FORMS)
def test_detects_quoting_and_wrapper_evasion_forms(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_QUOTED_MENTIONS)
def test_quoted_mentions_outside_a_shell_c_wrapper_are_not_flagged(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is False


# --- #1801 third round: correctness-review + security-review both FAILED the
# second (per-segment shlex-tokenizing) attempt too — splitting on raw-string
# separator characters BEFORE tokenizing let a quoted separator inside a git
# option's value bisect the invocation, and the narrowed shell-`-c` regex
# couldn't see a clustered shell flag (`bash -lc`). Closed by tokenizing each
# physical line ONCE (quote-aware) and splitting on the resulting SEPARATOR
# TOKENS instead of raw characters.


@pytest.mark.parametrize("cmd", corpus.COMMIT_THIRD_ROUND_FORMS)
def test_detects_third_round_evasion_forms(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_THIRD_ROUND_NEGATIVES)
def test_third_round_negatives_and_disclosed_gaps(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is False


def test_extract_shell_dash_c_bodies_recurses_into_multiline_nested_command() -> None:
    """A `bash -c` argument that itself contains multiple newline-separated
    commands must still be scanned line-by-line for a nested commit."""
    assert detect.is_git_commit_command(corpus.COMMIT_MULTILINE_SHELL_C) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_VALUE_TAKING_OPTION_FORMS)
def test_detects_commits_with_value_taking_global_options(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


def test_decoy_redirect_segment_still_detected_as_a_commit() -> None:
    """Re-pin the second/third-round decoy-redirect finding's DETECTION
    half (target RESOLUTION was `resolve_commit_targets()`, deleted #1904):
    every matching segment in a multi-segment command must still be found,
    not just the first."""
    assert detect.is_git_commit_command(corpus.COMMIT_DECOY_THEN_REAL) is True


# --- #1801 fourth round: security-review + correctness-review both found
# real false negatives in the third round's tokenize-once-per-line design
# too — a re-enabled shlex comment stripper, separator tokens glued to
# adjacent punctuation, path-qualified interpreters, one-level-only nesting
# despite the docstring claiming recursion, a shared (rather than per-
# wrapper) value-taking-option table, and a per-line split that broke a
# multi-line quoted value while a bare newline with no line-split at all
# would have missed a second real commit on its own line.


@pytest.mark.parametrize("cmd", corpus.COMMIT_FOURTH_ROUND_FORMS)
def test_detects_fourth_round_evasion_forms(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


def test_multiline_quoted_message_with_leading_semicolon_still_detected() -> None:
    """The third round's per-line pre-split broke exactly this shape: a
    semicolon on the SAME physical line as the start of a multi-line
    quoted `-m` message made that line fail to tokenize (unbalanced
    quote), and the naive-split fallback then lost the semicolon as a
    recognized separator token entirely."""
    assert detect.is_git_commit_command(corpus.COMMIT_MULTILINE_MESSAGE) is True


def test_fourth_round_negatives_and_disclosed_gaps() -> None:
    # `-o pipefail` (a separate-value option) before `-c` remains a
    # disclosed gap — pinned as documented current behavior, not asserted
    # as correct, so a future change to it is a deliberate decision.
    assert detect.is_git_commit_command(corpus.COMMIT_PIPEFAIL_SHELL_C) is False


# --- #1801 fifth round: a closing-pass re-review found an error-severity
# bug in the fourth round's own fix (`_mask_bare_newlines` preserved a
# POSIX line-continuation pair verbatim instead of deleting it, exactly
# like a real shell does) plus several genuinely new, narrower evasion
# forms now explicitly disclosed in KNOWN RESIDUAL GAPS rather than fixed
# (redirection before the command word, command substitution, `env -S`,
# a clustered shell flag with `c` not last, and bypass-flag detection
# staying quote-unaware) — a regex/token heuristic converges but never
# fully completes; see this module's own docstring.


@pytest.mark.parametrize("cmd", corpus.COMMIT_FIFTH_ROUND_FORMS)
def test_detects_fifth_round_evasion_forms(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


def test_line_continuation_does_not_break_a_real_escaped_character() -> None:
    """The line-continuation fix must not regress ordinary backslash-
    escaping of a non-newline character."""
    assert detect.is_git_commit_command(corpus.COMMIT_ESCAPED_COMMAND_WORD) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_FIFTH_ROUND_GAPS)
def test_fifth_round_disclosed_gaps(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is False


# --- #1801 sixth round: a final gate-corroboration pass found two more
# convergent (both security-review and correctness-review independently
# raised the `doas` one), cheap, well-specified bugs: `doas` was added to
# `_WRAPPER_WORDS` without a matching `_WRAPPER_VALUE_TAKING_OPTS` entry
# (unlike its sibling `sudo`), and `_match_commit_tokens` decided "was
# this option's value `=`-attached?" from the TRUTHINESS of the
# partitioned value rather than whether `=` was actually present — an
# option with a present-but-EMPTY attached value (`--namespace=`) was
# misparsed as needing a separate-token value and swallowed `commit`.


@pytest.mark.parametrize("cmd", corpus.COMMIT_SIXTH_ROUND_WRAPPER_FORMS)
def test_detects_sixth_round_wrapper_option_forms(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_EMPTY_ATTACHED_VALUE_FORMS)
def test_empty_attached_value_does_not_swallow_commit(cmd: str) -> None:
    assert detect.is_git_commit_command(cmd) is True


@pytest.mark.parametrize("cmd", corpus.COMMIT_SPLIT_COMMAND_WORD_FORMS)
def test_command_word_split_by_quotes_or_backslash_is_detected(cmd: str) -> None:
    assert detect.is_git_commit_invocation(cmd) is True
