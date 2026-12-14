"""`hook_output.block`: the one writer of an exit-2 block reason."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_LIB_DIR = Path(__file__).resolve().parents[2] / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from hook_output import block  # type: ignore[import-not-found]

# Literal on purpose: the test pins the exact text the model reads.
_USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself.\n"


def test_block_writes_each_line_to_both_channels_and_returns_2(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = block(["BLOCKED: no.", "", "Why."])

    assert exit_code == 2
    assert capsys.readouterr() == ("BLOCKED: no.\n\nWhy.\n", "BLOCKED: no.\n\nWhy.\n")


def test_block_without_stdout_writes_stderr_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    block(["BLOCKED: no."], stdout=False)

    assert capsys.readouterr() == ("", "BLOCKED: no.\n")


@pytest.mark.parametrize(
    "message", ["BLOCKED: no.", "BLOCKED: no.\n"], ids=["unterminated", "terminated"]
)
def test_block_writes_a_preformatted_message_verbatim(
    message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    block(message)

    assert capsys.readouterr() == (message, message)


@pytest.mark.parametrize(
    "message",
    [["BLOCKED: no."], "BLOCKED: no.", "BLOCKED: no.\n"],
    ids=["lines", "unterminated", "terminated"],
)
def test_user_remedy_adds_its_own_line_to_stderr(
    message: list[str] | str, capsys: pytest.CaptureFixture[str]
) -> None:
    block(message, user_remedy=True)

    assert capsys.readouterr().err == f"BLOCKED: no.\n{_USER_REMEDY_LINE}"


def test_user_remedy_leaves_stdout_unchanged(
    capsys: pytest.CaptureFixture[str],
) -> None:
    block("BLOCKED: no.", user_remedy=True)

    assert capsys.readouterr().out == "BLOCKED: no."
