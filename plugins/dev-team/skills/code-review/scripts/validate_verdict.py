"""Validate a finding-verifier's raw output against the verdict contract.

The verifier returns a JSON object ``{"verdict", "evidence",
"failureScenario"}`` for one review issue. This module decides, without a
model, whether that output is usable:

- ``verdict`` is exactly ``CONFIRMED``, ``PLAUSIBLE``, or ``REFUTED``.
- ``evidence`` is a non-blank string.
- ``failureScenario`` is a non-blank string for CONFIRMED and PLAUSIBLE; a
  REFUTED verdict may leave it empty or null.
- A REFUTED verdict must quote a real code line near the issue, so a
  refutation cannot rest on a paraphrase the model invented. A comment line
  (one starting with ``#``, ``//``, ``/*``, ``*``, ``--``, ``<!--``, or a
  docstring quote) does not count: a comment is text a change can plant.

``validate()`` is pure. The CLI reads the file and the raw output, prints the
result as JSON, and always exits 0 for a well-formed invocation; a missing
``--file`` or ``--line``, or an unreadable ``--output-from``, exits 2.

Usage:
    validate_verdict.py --file <repo-relative path> --line <n> < raw.txt
    validate_verdict.py --file <repo-relative path> --line <n> --output-from raw.txt

Every ``error`` starts with exactly one reason word: ``empty``, ``json``,
``verdict``, ``evidence``, ``failureScenario``, ``quote``, or ``unreadable``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Reach the sibling modules regardless of cwd or sys.path mode.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

_HOOKS_LIB_DIR = _HERE.parents[2] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

from source_files import read_lines, repo_root
from stdin_guard import read_stdin_or_exit  # type: ignore[import-not-found]
from validate_review_output import SHAPE_EMPTY, extract_json_object
from verdicts import (
    REASON_EMPTY,
    REASON_EVIDENCE,
    REASON_FAILURE_SCENARIO,
    REASON_JSON,
    REASON_QUOTE,
    REASON_UNREADABLE,
    REASON_VERDICT,
    VERDICT_REFUTED,
    VERDICTS,
)

#: A refutation must quote a line within this many lines of the issue line,
#: in both directions, inclusive.
QUOTE_WINDOW = 10

#: A quoted line shorter than this is too generic (`return;`, `}`) to show
#: the verifier read the code.
MIN_QUOTE_CHARS = 8

EXIT_USAGE = 2


def _invalid(reason: str, detail: str) -> dict:
    return {
        "valid": False,
        "verdict": None,
        "evidence": None,
        "failureScenario": None,
        "reason": reason,
        "error": f"{reason}: {detail}",
    }


def _is_blank(value) -> bool:
    return not isinstance(value, str) or not value.strip()


def _collapse(text: str) -> str:
    return " ".join(text.split())


#: A line that starts with one of these is a comment or docstring marker. A
#: quote of only such lines proves nothing about what the code does, and a
#: comment is text an attacker can plant in the changed file.
_COMMENT_PREFIXES = ("#", "//", "/*", "*", "--", "<!--", '"""', "'''")


def _is_comment_line(text: str) -> bool:
    return text.strip().startswith(_COMMENT_PREFIXES)


def _quotes_a_nearby_line(evidence: str, file_lines: list[str], line: int) -> bool:
    """True when ``evidence`` holds, verbatim, a code line of at least
    ``MIN_QUOTE_CHARS`` characters from within ``QUOTE_WINDOW`` lines of
    ``line``. A comment line never counts. Whitespace runs are collapsed on
    both sides; case is kept."""
    haystack = _collapse(evidence)
    first = max(1, line - QUOTE_WINDOW)
    for text in file_lines[first - 1 : line + QUOTE_WINDOW]:
        candidate = _collapse(text)
        if (
            len(candidate) >= MIN_QUOTE_CHARS
            and not _is_comment_line(candidate)
            and candidate in haystack
        ):
            return True
    return False


def _quote_rejection(
    evidence: str, file_lines: list[str] | None, line: int | None
) -> dict | None:
    """The rejection for a REFUTED verdict whose quote cannot be checked or
    does not match, or ``None`` when the quote holds."""
    if file_lines is None:
        return _invalid(
            REASON_UNREADABLE,
            "the file could not be read, so the refutation cannot be checked",
        )
    if line is None or line < 1:
        return _invalid(
            REASON_QUOTE, "the issue has no line to check the quote against"
        )
    if not _quotes_a_nearby_line(evidence, file_lines, line):
        return _invalid(
            REASON_QUOTE,
            f"a REFUTED result must quote a non-comment source line of at least "
            f"{MIN_QUOTE_CHARS} characters within {QUOTE_WINDOW} lines of the issue",
        )
    return None


def quote_holds(evidence: str, file_lines: list[str] | None, line: int | None) -> bool:
    """True when ``evidence`` passes the quote check against ``file_lines`` at
    ``line``: the file is readable, ``line`` is 1 or more, and the evidence
    quotes a qualifying nearby line."""
    return _quote_rejection(evidence, file_lines, line) is None


def validate(raw: str, file_lines: list[str] | None, line: int | None) -> dict:
    """Check ``raw`` against the verdict contract.

    ``file_lines`` is the issue's file split into lines, or ``None`` when the
    file is unreadable or absent; ``line`` is the issue's 1-based line, or
    ``None`` when the issue has none (a line below 1 counts as none). Returns
    ``{"valid", "verdict", "evidence", "failureScenario", "reason", "error"}``;
    ``reason`` is ``None`` when valid, else the one reason word that starts
    ``error``.
    """
    extracted = extract_json_object(raw)
    if extracted.failure_shape == SHAPE_EMPTY:
        return _invalid(REASON_EMPTY, "the output was blank")
    if extracted.failure_shape is not None:
        return _invalid(REASON_JSON, extracted.error or "no JSON object")
    parsed = extracted.parsed
    if not isinstance(parsed, dict):
        return _invalid(REASON_JSON, "the output must be a JSON object")

    verdict = parsed.get("verdict")
    if verdict not in VERDICTS:
        return _invalid(
            REASON_VERDICT, "must be exactly CONFIRMED, PLAUSIBLE, or REFUTED"
        )

    evidence = parsed.get("evidence")
    if _is_blank(evidence):
        return _invalid(REASON_EVIDENCE, "must be a non-blank string")

    scenario = parsed.get("failureScenario")
    if verdict == VERDICT_REFUTED:
        if scenario is not None and not isinstance(scenario, str):
            return _invalid(REASON_FAILURE_SCENARIO, "must be a string or null")
        rejection = _quote_rejection(evidence, file_lines, line)
        if rejection is not None:
            return rejection
    elif _is_blank(scenario):
        return _invalid(
            REASON_FAILURE_SCENARIO,
            "must be a non-blank string for CONFIRMED and PLAUSIBLE",
        )

    return {
        "valid": True,
        "verdict": verdict,
        "evidence": evidence,
        "failureScenario": scenario,
        "reason": None,
        "error": None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a finding-verifier verdict read from stdin "
        "or from --output-from."
    )
    parser.add_argument("--file", required=True, help="repo-relative path of the issue")
    parser.add_argument("--line", required=True, type=int, help="1-based issue line")
    parser.add_argument(
        "--output-from",
        help="read the verifier's raw output from this file instead of stdin",
    )
    args = parser.parse_args(argv)

    if args.output_from is not None:
        try:
            raw = Path(args.output_from).read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            parser.error(f"--output-from {args.output_from} is not readable: {error}")
    else:
        raw = read_stdin_or_exit("--output-from")
    result = validate(raw, read_lines(repo_root(), args.file), args.line)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
