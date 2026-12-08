"""Deterministic half of the ``/code-review --deep`` gap sweep.

After the panel has reported, one extra ``correctness-review`` dispatch looks
for defects the panel's findings do not hold. This module owns every decision
around that dispatch that a model must not make:

- ``prompt``: the text the sweep dispatch receives: the findings already
  reported, the optional focus list, and what to report.

Usage:
    gap_sweep.py prompt --aggregate <path> [--focus-prompt <file>]

Bad input exits 2 with an empty stdout and the reason on stderr.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Reach the sibling modules regardless of cwd or sys.path mode.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from refute_pass import EXIT_BAD_INPUT, InputError, load_aggregate

#: The most findings one sweep may add to the review.
MAX_SWEEP_FINDINGS = 8

#: What a first pass tends to miss; the sweep looks here first.
MISS_PATTERNS = (
    "moved or extracted code that dropped a guard",
    "a lock scope that shrank",
    "a flipped config default",
    "setup/teardown asymmetry in tests",
)

REPORTED_HEADING = "## Findings already reported"
NO_FINDINGS_MARKER = "(none)"
_MISSING = "?"


def _reported_line(issue: dict) -> str:
    """``<file>:<line> [<severity>] <message>`` on one line."""
    file = issue.get("file") or _MISSING
    line = issue.get("line", _MISSING)
    severity = issue.get("severity") or _MISSING
    message = " ".join(str(issue.get("message") or "").split())
    return f"{file}:{line} [{severity}] {message}".rstrip()


def _reported_lines(aggregate: dict) -> list[str]:
    """One line per panel issue of any severity, in aggregate order (agent
    order, then issue order)."""
    return [
        _reported_line(issue)
        for agent in aggregate["agents"]
        if isinstance(agent, dict)
        for issue in agent.get("issues") or []
        if isinstance(issue, dict)
    ]


def _instruction() -> str:
    patterns = "\n".join(f"- {pattern}" for pattern in MISS_PATTERNS)
    return (
        "## Gap sweep\n\n"
        "Review the same change again. Report only defects that the list "
        "above does not hold. Report only `error` or `warning` findings, at "
        f"most {MAX_SWEEP_FINDINGS}, each with a `file` and a `line`.\n\n"
        "Look first for what a first pass tends to miss:\n\n"
        f"{patterns}\n\n"
        "An empty `issues` list is a valid answer. Do not pad it."
    )


def build_prompt(aggregate: dict, focus_text: str = "") -> str:
    """The sweep prompt for the panel's ``aggregate``. ``focus_text`` is added
    verbatim after the findings list when it holds more than whitespace."""
    reported = "\n".join(_reported_lines(aggregate)) or NO_FINDINGS_MARKER
    parts = [f"{REPORTED_HEADING}\n\n{reported}"]
    if focus_text.strip():
        parts.append(focus_text)
    parts.append(_instruction())
    return "\n\n".join(parts) + "\n"


def _load_panel_aggregate(path: str) -> dict:
    aggregate = load_aggregate(path)
    if not isinstance(aggregate.get("agents"), list):
        raise InputError(f"--aggregate {path} must hold an object with an agents list")
    return aggregate


def _read_focus_prompt(path: str | None) -> str:
    if path is None:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        raise InputError(f"--focus-prompt {path} is not readable: {error}") from error


def _cmd_prompt(args: argparse.Namespace) -> str:
    aggregate = _load_panel_aggregate(args.aggregate)
    return build_prompt(aggregate, _read_focus_prompt(args.focus_prompt))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prompt = commands.add_parser("prompt", help="print the sweep prompt")
    prompt.add_argument("--aggregate", required=True)
    prompt.add_argument("--focus-prompt")
    prompt.set_defaults(run=_cmd_prompt)
    args = parser.parse_args(argv)

    try:
        output = args.run(args)
    except InputError as error:
        print(f"gap_sweep.py: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
