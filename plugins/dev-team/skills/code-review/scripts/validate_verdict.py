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
  does not count, because a comment is text a change can plant. A comment
  line starts with ``#``, ``//``, ``* ``, ``*/``, or ``-- ``, or it lies in
  or on a triple-quote, ``/* ... */``, or ``<!-- ... -->`` span, tracked from
  line 1 of the file. A span opens at its opener anywhere in a line, so the
  line that holds the opener counts as comment even when code precedes the
  opener (``query = '''``): a refutation never rests on such a line.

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
from collections.abc import Callable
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

# QUOTE_WINDOW, MIN_QUOTE_CHARS, and the comment markers below are stated in
# agents/finding-verifier.md and docs/adr/0048-*.md. Change those two files
# with these values.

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


#: A line that starts with one of these is a comment. A quote of only such
#: lines proves nothing about what the code does, and a comment is text an
#: attacker can plant in the changed file. ``*p = value``, ``*args``, and
#: ``--count;`` are code.
_COMMENT_PREFIXES = ("#", "//", "* ", "*/", "-- ")

#: Span openers and the text that closes each. A span opens at an opener
#: anywhere in a line, with any string prefix (``r"""``, ``f'''``) before it, and
#: runs to the line that holds the closer. The opener line, every line
#: between, and the closer line count as comment. An opener and its closer on
#: one line make that single line a comment. The opener line counts even when
#: code precedes the opener: that is fail-safe, because a refutation that
#: quotes it is rejected, so the issue stays scored. A match inside a string
#: (the ``/*`` of ``"src/*.py"``) opens a span too, which only rejects more.
_SPANS = {'"""': '"""', "'''": "'''", "/*": "*/", "<!--": "-->"}


def _first_opener(text: str) -> str | None:
    """The span opener that occurs first in ``text``, or ``None``."""
    found = [(text.index(o), o) for o in _SPANS if o in text]
    return min(found)[1] if found else None


def _comment_flags(file_lines: list[str]) -> list[bool]:
    """One flag per file line: True when the line is a comment or inside a
    comment or docstring span. Scans from line 1, so a span that opens above
    the quote window still covers its lines inside the window."""
    flags = []
    closer = None
    for raw in file_lines:
        text = raw.strip()
        if closer is not None:
            flags.append(True)
            if closer in text:
                closer = None
        elif text.startswith(_COMMENT_PREFIXES):
            flags.append(True)
        elif (opener := _first_opener(text)) is not None:
            flags.append(True)
            after_opener = text[text.index(opener) + len(opener) :]
            if _SPANS[opener] not in after_opener:
                closer = _SPANS[opener]
        else:
            flags.append(False)
    return flags


def _quotes_a_nearby_line(evidence: str, file_lines: list[str], line: int) -> bool:
    """True when ``evidence`` holds, verbatim, a code line of at least
    ``MIN_QUOTE_CHARS`` characters from within ``QUOTE_WINDOW`` lines of
    ``line``. A comment or docstring line never counts. Whitespace runs are
    collapsed on both sides; case is kept."""
    haystack = _collapse(evidence)
    is_comment = _comment_flags(file_lines)
    first = max(1, line - QUOTE_WINDOW)
    for number in range(first, min(len(file_lines), line + QUOTE_WINDOW) + 1):
        candidate = _collapse(file_lines[number - 1])
        if (
            len(candidate) >= MIN_QUOTE_CHARS
            and not is_comment[number - 1]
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


def check_shape(raw: str) -> dict:
    """Check ``raw`` against the verdict contract except the quote check.

    Returns the ``validate()`` result shape. A valid result holds the parsed
    ``verdict``, ``evidence``, and ``failureScenario``; a REFUTED one is still
    unchecked against the file. An invalid result names its reason.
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


def validate_reading(
    raw: str, read_file_lines: Callable[[], list[str] | None], line: int | None
) -> dict:
    """``validate()`` with the file read on demand: ``read_file_lines`` is
    called only for a REFUTED verdict that passed ``check_shape``, the one
    verdict that needs a quote check."""
    result = check_shape(raw)
    if result["valid"] and result["verdict"] == VERDICT_REFUTED:
        rejection = _quote_rejection(result["evidence"], read_file_lines(), line)
        if rejection is not None:
            return rejection
    return result


def validate(raw: str, file_lines: list[str] | None, line: int | None) -> dict:
    """Check ``raw`` against the verdict contract.

    ``file_lines`` is the issue's file split into lines, or ``None`` when the
    file is unreadable or absent; ``line`` is the issue's 1-based line, or
    ``None`` when the issue has none (a line below 1 counts as none). Returns
    ``{"valid", "verdict", "evidence", "failureScenario", "reason", "error"}``;
    ``reason`` is ``None`` when valid, else the one reason word that starts
    ``error``.
    """
    return validate_reading(raw, lambda: file_lines, line)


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
    result = validate_reading(
        raw, lambda: read_lines(repo_root(), args.file), args.line
    )
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
