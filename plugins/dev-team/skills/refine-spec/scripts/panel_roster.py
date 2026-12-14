"""Decide Panel coverage, report flags, and the next step; pure, no I/O.

The roster is the one table of panelists and whether each is required. A
required panelist with no result is `not run`; so is a conditional one with
neither a result nor a skip reason. A failed or not-run panelist makes the
review partial; a skipped one does not.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from panel_output import FAILED, RAN, SKIPPED

NOT_RUN = "not run"
SECURITY_PANELIST = "security-engineer"
GHERKIN_PANELISTS = ("gherkin-quality-critic-1", "gherkin-quality-critic-2")
TRIGGER_MISSING = "trigger quote missing"
TRIGGER_NOT_FOUND = "trigger quote not found"

FLAG_PARTIAL = "partial"
FLAG_WORKING_TREE = "working tree changed"
FLAG_AGENT_MEMORY = "agent memory updated"
FLAG_DUPLICATES = "duplicates not reviewed"

NEXT_RERUN = "rerun"
NEXT_INCOMPLETE = "incomplete"
NEXT_ANSWER = "answer-questions"
NEXT_SPECS = "specs"

_INVALID_STATUS = "invalid panel status"
_COVERAGE_STATUSES = (RAN, SKIPPED, FAILED)


class Panelist(NamedTuple):
    """One roster row: the agent name and whether every run needs it."""

    name: str
    required: bool


ROSTER = (
    Panelist("plan-review-acceptance", True),
    Panelist("plan-review-strategic", True),
    Panelist("plan-review-design", True),
    Panelist("plan-review-ux", True),
    Panelist(SECURITY_PANELIST, False),
    *(Panelist(name, False) for name in GHERKIN_PANELISTS),
)
REQUIRED_PANELISTS = tuple(p.name for p in ROSTER if p.required)


class CoverageEntry(NamedTuple):
    """One Panel coverage row.

    `status` is `ran`, `skipped`, `failed`, or `not run`. `trigger` is set only
    for a `security-engineer` that ran: `{"quote", "source"}` or `{"error"}`.
    """

    panelist: str
    status: str
    reason: str | None
    trigger: dict[str, str] | None


class NextStep(NamedTuple):
    """What the user does next, with the panelists the advice names."""

    kind: str
    failed: tuple[str, ...]
    not_run: tuple[str, ...]


def _status_and_reason(stored: Any) -> tuple[str, str | None]:
    if not isinstance(stored, dict) or stored.get("status") not in _COVERAGE_STATUSES:
        return FAILED, _INVALID_STATUS
    status = stored["status"]
    reason = stored.get("reason")
    if status == RAN:
        return RAN, None
    if not isinstance(reason, str) or not reason.strip():
        return FAILED, _INVALID_STATUS
    return status, reason


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _trigger(panelist: str, triggers: Mapping[str, Any]) -> dict[str, str] | None:
    if panelist != SECURITY_PANELIST:
        return None
    stored = triggers.get(panelist)
    if isinstance(stored, dict):
        if _is_text(stored.get("error")):
            return {"error": stored["error"]}
        if _is_text(stored.get("quote")) and _is_text(stored.get("source")):
            return {"quote": stored["quote"], "source": stored["source"]}
    return {"error": TRIGGER_MISSING}


def coverage(
    panel: Mapping[str, Any], triggers: Mapping[str, Any]
) -> list[CoverageEntry]:
    """Return one entry per roster panelist, in roster order.

    `panel` and `triggers` are the `panel` and `triggers` maps of
    `validated.json`. A panelist off the roster is ignored.
    """
    entries = []
    for panelist in ROSTER:
        if panelist.name not in panel:
            entries.append(CoverageEntry(panelist.name, NOT_RUN, None, None))
            continue
        status, reason = _status_and_reason(panel[panelist.name])
        trigger = _trigger(panelist.name, triggers) if status == RAN else None
        entries.append(CoverageEntry(panelist.name, status, reason, trigger))
    return entries


def is_partial(entries: Iterable[CoverageEntry]) -> bool:
    """Return whether any panelist failed or did not run."""
    return any(entry.status in (FAILED, NOT_RUN) for entry in entries)


def flags(
    partial: bool, worktree: Mapping[str, Any], undecided_groups: int = 0
) -> list[str]:
    """Return the report flags, in the order they print.

    `worktree` is `worktree.json`: paths changed outside agent memory, and
    paths changed under `.claude/agent-memory/`. `undecided_groups` counts
    overlap groups that consolidation neither merged nor kept separate.
    """
    result = []
    if partial:
        result.append(FLAG_PARTIAL)
    if worktree.get("changed"):
        result.append(FLAG_WORKING_TREE)
    if worktree.get("agent_memory"):
        result.append(FLAG_AGENT_MEMORY)
    if undecided_groups > 0:
        result.append(FLAG_DUPLICATES)
    return result


def next_step(entries: Iterable[CoverageEntry], questions_remaining: int) -> NextStep:
    """Pick the next step: re-run, complete the review, answer questions, or `/specs`."""
    entries = list(entries)
    failed = tuple(e.panelist for e in entries if e.status == FAILED)
    not_run = tuple(e.panelist for e in entries if e.status == NOT_RUN)
    if failed:
        return NextStep(NEXT_RERUN, failed, not_run)
    if not_run:
        return NextStep(NEXT_INCOMPLETE, failed, not_run)
    if questions_remaining > 0:
        return NextStep(NEXT_ANSWER, (), ())
    return NextStep(NEXT_SPECS, (), ())
