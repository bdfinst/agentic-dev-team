"""Aggregate helpers shared by the ``/code-review --deep`` scripts.

``refute_pass.py`` and ``gap_sweep.py`` both read the step 5 aggregate, walk
its issues, rescore it, and refuse an input they cannot trust. This leaf
module holds what they share, so neither script imports the other: how an
aggregate is loaded, how its issues are walked, the status rules of the
single-pass path, and the exit code of an untrusted input.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

EXIT_BAD_INPUT = 2

#: ``security-review`` category for text in the changed code that tries to
#: steer the reviewer. Such an issue is never sent to a verifier: the verifier
#: reads the same file, so the planted text could steer it too.
REVIEW_MANIPULATION_CATEGORY = "A08.review-manipulation"

_REVIEW_MANIPULATION_NORMALIZED = REVIEW_MANIPULATION_CATEGORY.casefold()

#: Severities whose issues go to a verifier. It matches
#: ``finding_signature.ACTIONABLE_SEVERITIES`` today, but the two answer
#: different questions (what a verifier checks, what starts a fix round).
VERIFIABLE_SEVERITIES = frozenset({"error", "warning"})

_STATUS_WORD_RE = re.compile(r"^(?:PASS|WARN|FAIL)\b")


class InputError(Exception):
    """An input the pass cannot trust; the CLI reports it and exits 2."""


def is_review_manipulation_category(value) -> bool:
    """True when ``value`` is the review-manipulation category, compared after
    strip and case-fold so a variant spelling is still caught."""
    return (
        isinstance(value, str)
        and value.strip().casefold() == _REVIEW_MANIPULATION_NORMALIZED
    )


def iter_panel_issues(aggregate: dict) -> Iterator[tuple[str, int, dict]]:
    """``(agent name, index in that agent's issues list, issue)`` for every
    issue of every ``agents[]`` entry, in agent order then issue order. Entries
    and issues that are not objects are skipped, and the index still counts
    them."""
    for agent in aggregate.get("agents") or []:
        if not isinstance(agent, dict):
            continue
        name = str(agent.get("agentName", ""))
        for index, issue in enumerate(agent.get("issues") or []):
            if isinstance(issue, dict):
                yield name, index, issue


def load_json(path: str, label: str):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InputError(f"{label} {path} is not readable JSON: {error}") from error


def load_aggregate(path: str) -> dict:
    aggregate = load_json(path, "--aggregate")
    if not isinstance(aggregate, dict):
        raise InputError(f"--aggregate {path} must hold a JSON object")
    return aggregate


def overall_from_totals(totals: dict, dispatch_failures: list) -> str:
    """The single-pass Status rule from ``output-format.md``: a dispatch
    failure or any error is ``fail``; otherwise any warning or suggestion is
    ``warn``; else ``pass``. It differs from ``consolidate.py``'s sliced rule.
    Step 6a's escalation override (``overall: fail``) is applied after
    ``apply``, not here."""
    if dispatch_failures or totals.get("errors", 0) > 0:
        return "fail"
    if totals.get("warnings", 0) > 0 or totals.get("suggestions", 0) > 0:
        return "warn"
    return "pass"


def with_status_word(summary, overall: str) -> str:
    """``summary`` with its leading PASS/WARN/FAIL word set to ``overall``."""
    return _STATUS_WORD_RE.sub(overall.upper(), str(summary or ""), count=1)
