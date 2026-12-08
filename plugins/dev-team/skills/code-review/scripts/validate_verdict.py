"""Validate a finding-verifier's raw output against the verdict contract.

The verifier returns a JSON object ``{"verdict", "evidence",
"failureScenario"}`` for one review issue. This module decides, without a
model, whether that output is usable:

- ``verdict`` is exactly ``CONFIRMED``, ``PLAUSIBLE``, or ``REFUTED``.
- ``evidence`` is a non-blank string.
- ``failureScenario`` is a non-blank string for CONFIRMED and PLAUSIBLE; a
  REFUTED verdict may leave it empty or null.
- A REFUTED verdict must quote a real source line near the issue, so a
  refutation cannot rest on a paraphrase the model invented.

``validate()`` is pure. The CLI reads the file and the raw output, prints the
result as JSON, and always exits 0 for a well-formed invocation; a missing
``--file`` or ``--line`` exits 2.

Usage:
    validate_verdict.py --file <repo-relative path> --line <n> < raw.txt

Every ``error`` starts with exactly one reason word: ``empty``, ``json``,
``verdict``, ``evidence``, ``failureScenario``, ``quote``, or ``unreadable``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from validate_review_output import SHAPE_EMPTY, extract_json_object

#: Verdict values a verifier may return.
VERDICTS = ("CONFIRMED", "PLAUSIBLE", "REFUTED")

#: A refutation must quote a line within this many lines of the issue line,
#: in both directions, inclusive.
QUOTE_WINDOW = 10

#: A quoted line shorter than this is too generic (`return;`, `}`) to show
#: the verifier read the code.
MIN_QUOTE_CHARS = 8

#: Seconds allowed for the repo-root lookup.
GIT_TIMEOUT_SECONDS = 5

EXIT_USAGE = 2


def _invalid(reason: str, detail: str) -> dict:
    return {
        "valid": False,
        "verdict": None,
        "evidence": None,
        "failureScenario": None,
        "error": f"{reason}: {detail}",
    }


def _is_blank(value) -> bool:
    return not isinstance(value, str) or not value.strip()


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _quotes_a_nearby_line(evidence: str, file_lines: list[str], line: int) -> bool:
    """True when ``evidence`` holds, verbatim, a line of at least
    ``MIN_QUOTE_CHARS`` characters from within ``QUOTE_WINDOW`` lines of
    ``line``. Whitespace runs are collapsed on both sides; case is kept."""
    haystack = _collapse(evidence)
    first = max(1, line - QUOTE_WINDOW)
    for text in file_lines[first - 1 : line + QUOTE_WINDOW]:
        candidate = _collapse(text)
        if len(candidate) >= MIN_QUOTE_CHARS and candidate in haystack:
            return True
    return False


def _check_quote(
    evidence: str, file_lines: list[str] | None, line: int | None
) -> dict | None:
    """The rejection for a REFUTED verdict whose quote cannot be checked or
    does not match, or ``None`` when the quote holds."""
    if file_lines is None:
        return _invalid(
            "unreadable",
            "the file could not be read, so the refutation cannot be checked",
        )
    if line is None:
        return _invalid("quote", "the issue has no line to check the quote against")
    if not _quotes_a_nearby_line(evidence, file_lines, line):
        return _invalid(
            "quote",
            f"a REFUTED result must quote a source line of at least "
            f"{MIN_QUOTE_CHARS} characters within {QUOTE_WINDOW} lines of the issue",
        )
    return None


def validate(raw: str, file_lines: list[str] | None, line: int | None) -> dict:
    """Check ``raw`` against the verdict contract.

    ``file_lines`` is the issue's file split into lines, or ``None`` when the
    file is unreadable or absent; ``line`` is the issue's 1-based line, or
    ``None`` when the issue has none. Returns ``{"valid", "verdict",
    "evidence", "failureScenario", "error"}``.
    """
    extracted = extract_json_object(raw)
    if extracted.failure_shape == SHAPE_EMPTY:
        return _invalid("empty", "the output was blank")
    if extracted.failure_shape is not None:
        return _invalid("json", extracted.error or "no JSON object")
    parsed = extracted.parsed
    if not isinstance(parsed, dict):
        return _invalid("json", "the output must be a JSON object")

    verdict = parsed.get("verdict")
    if verdict not in VERDICTS:
        return _invalid("verdict", "must be exactly CONFIRMED, PLAUSIBLE, or REFUTED")

    evidence = parsed.get("evidence")
    if _is_blank(evidence):
        return _invalid("evidence", "must be a non-blank string")

    scenario = parsed.get("failureScenario")
    if verdict == "REFUTED":
        if scenario is not None and not isinstance(scenario, str):
            return _invalid("failureScenario", "must be a string or null")
        rejection = _check_quote(evidence, file_lines, line)
        if rejection is not None:
            return rejection
    elif _is_blank(scenario):
        return _invalid(
            "failureScenario", "must be a non-blank string for CONFIRMED and PLAUSIBLE"
        )

    return {
        "valid": True,
        "verdict": verdict,
        "evidence": evidence,
        "failureScenario": scenario,
        "error": None,
    }


def _repo_root() -> Path:
    """The git top-level directory, or the working directory outside a repo."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return Path.cwd()
    return Path(proc.stdout.strip())


def _normalize_path(value: str) -> str:
    """Same normalization as ``finding_signature``: forward slashes, no
    leading ``./``."""
    text = value.replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _read_lines(root: Path, file: str) -> list[str] | None:
    """The file's lines, or ``None`` when it cannot be read."""
    try:
        text = (root / _normalize_path(file)).read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        return None
    return text.splitlines()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a finding-verifier verdict read from stdin."
    )
    parser.add_argument("--file", required=True, help="repo-relative path of the issue")
    parser.add_argument("--line", required=True, type=int, help="1-based issue line")
    args = parser.parse_args(argv)

    result = validate(sys.stdin.read(), _read_lines(_repo_root(), args.file), args.line)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
