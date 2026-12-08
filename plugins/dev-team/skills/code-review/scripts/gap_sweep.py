"""Deterministic half of the ``/code-review --deep`` gap sweep.

After the panel has reported, one extra ``correctness-review`` dispatch looks
for defects the panel's findings do not hold. This module owns every decision
around that dispatch that a model must not make:

- ``prompt``: the text the sweep dispatch receives: the findings already
  reported, the optional focus list, and what to report.
- ``fold``: add the sweep's reply to the panel's aggregate. It keeps only new
  ``error``/``warning`` findings with a location, at most
  ``MAX_SWEEP_FINDINGS``, labels each ``source: "gap-sweep"``, and files it
  under ``correctness-review`` so the refute pass and the fix loop treat it
  as any other issue of that lens. A missing or invalid reply leaves the
  panel result standing. Kept issues are appended last to ``agents[]`` issues
  and to ``topFindings``; ``consolidate``'s ``topFindings`` sort is not
  applied again.

Usage:
    gap_sweep.py prompt --aggregate <path> [--focus-prompt <file>]
    gap_sweep.py fold   --aggregate <path> [--reply <reply.txt>]

Bad input exits 2 with an empty stdout and the reason on stderr.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

# Reach the sibling modules regardless of cwd or sys.path mode.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from aggregate_io import (
    EXIT_BAD_INPUT,
    VERIFIABLE_SEVERITIES,
    InputError,
    is_review_manipulation_category,
    iter_panel_issues,
    load_aggregate,
    overall_from_totals,
    with_status_word,
)
from consolidate import severity_rank, totals_bucket
from finding_signature import (
    LINE_TOLERANCE,
    finding_key,
    is_line_number,
    normalize_path,
)
from validate_review_output import classify_and_validate, extract_json_object

#: The most findings one sweep may add to the review.
MAX_SWEEP_FINDINGS = 8

#: What a first pass tends to miss; the sweep looks here first.
MISS_PATTERNS = (
    "moved or extracted code that dropped a guard",
    "a lock scope that shrank",
    "a flipped config default",
    "setup/teardown asymmetry in tests",
)

#: The reviewing lens the sweep runs as, and the label its issues carry.
SWEEP_AGENT = "correctness-review"
SWEEP_SOURCE = "gap-sweep"

STATUS_OK = "ok"
STATUS_EMPTY = "empty"
STATUS_FAILED = "failed"

#: The longest failure reason ``fold`` reports, so a long echoed value in a
#: malformed reply cannot flood the summary.
MAX_REASON_CHARS = 200

_OVERALL_RANK = {"pass": 0, "warn": 1, "fail": 2}

EMPTY_SENTENCE = "Gap sweep: no new findings."
NO_REPLY_REASON = "no readable reply was saved"

REPORTED_TITLE = "Findings already reported"
REPORTED_HEADING = f"## {REPORTED_TITLE}"
NO_FINDINGS_MARKER = "(none)"
#: Stands in for a file, line, or severity a panel issue lacks.
UNKNOWN_FIELD_PLACEHOLDER = "?"


def _reported_line(issue: dict) -> str:
    """``<file>:<line> [<severity>] <message>`` on one line."""
    file = issue.get("file") or UNKNOWN_FIELD_PLACEHOLDER
    line = issue.get("line")
    if not is_line_number(line):
        line = UNKNOWN_FIELD_PLACEHOLDER
    severity = issue.get("severity") or UNKNOWN_FIELD_PLACEHOLDER
    message = " ".join(str(issue.get("message") or "").split())
    return f"{file}:{line} [{severity}] {message}".rstrip()


def _reported_lines(aggregate: dict) -> list[str]:
    """One line per panel issue of any severity, in aggregate order (agent
    order, then issue order)."""
    return [_reported_line(issue) for _, _, issue in iter_panel_issues(aggregate)]


def _instruction() -> str:
    patterns = "\n".join(f"- {pattern}" for pattern in MISS_PATTERNS)
    return (
        "## Gap sweep\n\n"
        "Review the same change again. Report only defects that the "
        f'"{REPORTED_TITLE}" list does not hold. Report only '
        "`error` or `warning` findings, at "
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


def found_sentence(kept_count: int) -> str:
    return f"Gap sweep: {kept_count} new findings."


def failed_sentence(reason: str) -> str:
    return f"Gap sweep failed: {reason}; the panel result stands."


def _one_line(text) -> str:
    return " ".join(str(text).split())


def _with_sentence(summary, sentence: str) -> str:
    return f"{summary or ''} {sentence}".strip()


def _unchanged_with(aggregate: dict, gap_sweep: dict, sentence: str) -> dict:
    """``aggregate`` with only the sweep's status and one summary sentence
    added: the result of a sweep that adds nothing."""
    result = copy.deepcopy(aggregate)
    _drop_script_fields(result)
    result["summary"] = _with_sentence(aggregate.get("summary"), sentence)
    result["gapSweep"] = gap_sweep
    return result


def _reply_issues(raw_reply: str | None) -> tuple[list | None, str]:
    """The reply's ``issues`` list, or ``None`` with a one-line reason when
    the reply is missing or fails the lens output contract."""
    if raw_reply is None:
        return None, NO_REPLY_REASON
    verdict = classify_and_validate(raw_reply)
    if not verdict["valid"]:
        reason = f"the reply is not a valid lens reply ({verdict['shape']}): {verdict['error']}"
        return None, _one_line(reason)[:MAX_REASON_CHARS]
    return extract_json_object(raw_reply).parsed["issues"], ""


def _panel_locations(aggregate: dict) -> list[tuple[str, int]]:
    """``(normalized file, line)`` of every panel issue of any severity,
    refuted or not."""
    return [
        (normalize_path(issue.get("file")), issue["line"])
        for _, _, issue in iter_panel_issues(aggregate)
        if is_line_number(issue.get("line"))
    ]


def _is_keepable(issue: dict) -> bool:
    """An ``error``/``warning`` with a file and an integer line."""
    return (
        issue.get("severity") in VERIFIABLE_SEVERITIES
        and isinstance(issue.get("file"), str)
        and bool(normalize_path(issue.get("file")))
        and is_line_number(issue.get("line"))
    )


def _is_near(location: tuple[str, int], others: list[tuple[str, int]]) -> bool:
    file, line = location
    return any(
        file == other_file and abs(line - other_line) <= LINE_TOLERANCE
        for other_file, other_line in others
    )


def _panel_signatures(aggregate: dict) -> set[str]:
    """The identity signature of every panel issue, at any line."""
    return {
        finding_key({**issue, "agent": name}).signature
        for name, _, issue in iter_panel_issues(aggregate)
    }


def _sweep_signature(issue: dict) -> str:
    """The signature ``issue`` would have as a ``correctness-review`` issue."""
    return finding_key({**issue, "agent": SWEEP_AGENT}).signature


def _kept_issues(aggregate: dict, issues: list) -> list[dict]:
    """The issues to keep, each as the review will carry it (see
    ``_labelled``): the reply's keepable issues, errors first (reply order
    within a severity), without one that repeats a panel finding (same
    signature, any line), is near a panel issue, or is near an issue already
    kept, then the first ``MAX_SWEEP_FINDINGS``. Dedupe runs before the cap,
    and a more severe issue is considered first, so a warning never suppresses
    a nearby error and a cut issue suppresses nothing.

    The issue is labelled before it is compared, so the signature is the one
    the stored issue has later. A repeat of a panel finding is dropped at any
    line because a later round could otherwise carry a refutation of the sweep
    copy onto the panel finding."""
    ranked = sorted(
        (labelled for labelled in map(_labelled, issues) if _is_keepable(labelled)),
        key=lambda issue: -severity_rank(issue["severity"]),
    )
    panel_signatures = _panel_signatures(aggregate)
    seen = _panel_locations(aggregate)
    kept = []
    for issue in ranked:
        location = (normalize_path(issue["file"]), issue["line"])
        if _sweep_signature(issue) in panel_signatures or _is_near(location, seen):
            continue
        kept.append(issue)
        seen.append(location)
    return kept[:MAX_SWEEP_FINDINGS]


#: The issue fields of the lens output contract. A kept sweep issue holds only
#: these, so a reply cannot set an identity or verdict field such as ``agent``
#: or ``verdict``.
_LENS_ISSUE_FIELDS = (
    "severity",
    "confidence",
    "file",
    "line",
    "message",
    "suggestedFix",
    "category",
)


def _labelled(issue: dict) -> dict:
    """The kept issue as the review carries it: the contract fields of the
    reply issue and the sweep label. A review-manipulation category is dropped:
    it belongs to ``security-review``, and on a sweep issue it would exempt a
    made-up finding from verification."""
    kept = {
        field: issue[field]
        for field in _LENS_ISSUE_FIELDS
        if field in issue
        and not (field == "category" and is_review_manipulation_category(issue[field]))
    }
    return {**kept, "source": SWEEP_SOURCE}


def _top_finding(issue: dict) -> dict:
    return {
        "file": issue["file"],
        "line": issue["line"],
        "severity": issue["severity"],
        "message": issue.get("message"),
        "agents": [SWEEP_AGENT],
        "source": SWEEP_SOURCE,
    }


def _more_severe(first: str, second: str) -> str:
    return max(first, second, key=lambda word: _OVERALL_RANK.get(word, -1))


def _agent_entry(result: dict) -> dict:
    """The ``correctness-review`` entry of ``result["agents"]``, created empty
    when the panel had none. Its ``issues`` is always a list."""
    for agent in result["agents"]:
        if isinstance(agent, dict) and agent.get("agentName") == SWEEP_AGENT:
            if not isinstance(agent.get("issues"), list):
                agent["issues"] = []
            return agent
    entry = {"agentName": SWEEP_AGENT, "issues": []}
    result["agents"].append(entry)
    return entry


def _raise_status(entry: dict, kept: list[dict]) -> None:
    """Raise ``entry``'s status to what ``kept`` implies: ``fail`` when one is
    an error, else ``warn``. It never lowers a status."""
    implied = "fail" if any(i["severity"] == "error" for i in kept) else "warn"
    entry["status"] = _more_severe(str(entry.get("status")), implied)


def _drop_script_fields(result: dict) -> None:
    """Remove ``source`` and ``verdict`` from every panel issue and
    ``topFindings`` entry. Only the scripts write them, so a label a lens
    supplied cannot pass as the sweep's, or a verdict as the refute pass's."""
    for _, _, issue in iter_panel_issues(result):
        issue.pop("source", None)
        issue.pop("verdict", None)
    for entry in result.get("topFindings") or []:
        if isinstance(entry, dict):
            entry.pop("source", None)
            entry.pop("verdict", None)


def _with_found(aggregate: dict, labelled: list[dict], dropped_count: int) -> dict:
    result = copy.deepcopy(aggregate)
    _drop_script_fields(result)
    entry = _agent_entry(result)
    entry["issues"].extend(labelled)
    _raise_status(entry, labelled)
    result.setdefault("topFindings", []).extend(_top_finding(i) for i in labelled)
    totals = dict(result.get("totals") or {})
    for issue in labelled:
        bucket = totals_bucket(issue["severity"])
        totals[bucket] = totals.get(bucket, 0) + 1
    overall = _more_severe(
        str(aggregate.get("overall")),
        overall_from_totals(totals, aggregate.get("dispatchFailures") or []),
    )
    result.update(
        totals=totals,
        overall=overall,
        summary=_with_sentence(
            with_status_word(aggregate.get("summary"), overall),
            found_sentence(len(labelled)),
        ),
        gapSweep={
            "status": STATUS_OK,
            "findings": len(labelled),
            "dropped": dropped_count,
        },
    )
    return result


def fold_reply(aggregate: dict, raw_reply: str | None) -> dict:
    """A new aggregate with the sweep's ``raw_reply`` folded in; ``aggregate``
    is not changed. ``raw_reply`` is ``None`` when no reply was saved."""
    issues, reason = _reply_issues(raw_reply)
    if issues is None:
        sweep_status = {
            "status": STATUS_FAILED,
            "findings": 0,
            "dropped": 0,
            "reason": reason,
        }
        return _unchanged_with(aggregate, sweep_status, failed_sentence(reason))
    kept = _kept_issues(aggregate, issues)
    dropped_count = len(issues) - len(kept)
    if not kept:
        sweep_status = {"status": STATUS_EMPTY, "findings": 0, "dropped": dropped_count}
        return _unchanged_with(aggregate, sweep_status, EMPTY_SENTENCE)
    return _with_found(aggregate, kept, dropped_count)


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


def _read_reply(path: str | None) -> str | None:
    """The sweep's saved reply, or ``None`` when there is none to read."""
    if path is None:
        return None
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None


def _cmd_fold(args: argparse.Namespace) -> str:
    aggregate = _load_panel_aggregate(args.aggregate)
    return json.dumps(fold_reply(aggregate, _read_reply(args.reply))) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prompt = commands.add_parser("prompt", help="print the sweep prompt")
    prompt.add_argument("--aggregate", required=True)
    prompt.add_argument("--focus-prompt")
    prompt.set_defaults(run=_cmd_prompt)
    fold = commands.add_parser("fold", help="fold the sweep reply into the aggregate")
    fold.add_argument("--aggregate", required=True)
    fold.add_argument("--reply")
    fold.set_defaults(run=_cmd_fold)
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
