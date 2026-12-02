#!/usr/bin/env python3
"""run_report.py — per-session run report (#1167).

Composes one `session_id`'s view across three existing streams:
`.claude/metrics/boundary-events.jsonl` (denials/bypasses),
`.claude/metrics/cost-metering.jsonl` (tokens/$), and
`.claude/metrics/workflow-states.jsonl` (#1166, state dwell times).
Pure composition of already-deterministic data — no model tokens spent
parsing transcripts.

Hooks that failed open: `fail-open` boundary events are counted per hook, never
as verdicts. `hooks_failed_open` holds the session's own events;
`hooks_failed_open_no_session` holds events with no `session_id` (a hook that
could not read its payload). They cannot be tied to one session, so they are
bounded in time: only those at or after the session's earliest event (boundary
or workflow stream) are listed, so an old crash does not show in later
reports. A session with no timestamped event has no start, so none are
listed. With no session at all, every one is listed.

Join limitation (cost): `cost-metering.jsonl` entries are keyed by transcript
filename (see `hooks/lib/cost_meter.py::cmd_record()`), not `session_id` — the
Stop hook that writes it never learns the session ID. There is no reliable
join key today, so `cost` in the report is explicitly marked `joinable:
false` rather than guessing an attribution the data doesn't support.

Stdlib only. See ADR 0014 / ADR 0015.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import artifact_paths
import workflow_state


def _metrics_dir(cwd) -> Path:
    # Read-only composition: a pure path-join, no migration/creation side
    # effects (the three source streams are migrated by their own writers).
    return artifact_paths.metrics_dir(Path(cwd) if cwd else Path.cwd())


def _read_jsonl(path: Path) -> list:
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except (json.JSONDecodeError, ValueError):
            continue
    return entries


def _most_recent_session_id(cwd) -> str | None:
    """Most recent `session_id` across boundary-events + workflow-states,
    by event order within each stream (both are append-only chronological
    logs, so the last matching entry is the most recent)."""
    metrics = _metrics_dir(cwd)
    candidates = _read_jsonl(metrics / "boundary-events.jsonl") + _read_jsonl(
        metrics / "workflow-states.jsonl"
    )
    for event in reversed(candidates):
        session_id = event.get("session_id")
        if session_id:
            return session_id
    return None


def _boundary_summary(events: list, session_id: str) -> dict:
    events = [e for e in events if e.get("session_id") == session_id]
    rejection_count = sum(1 for e in events if e.get("decision") == "block")
    bypass_count = sum(1 for e in events if e.get("decision") == "bypass")
    denials_by_cause: dict = {}
    for e in events:
        if e.get("decision") in ("block", "warn"):
            cause = e.get("matched_rule", "unknown")
            denials_by_cause[cause] = denials_by_cause.get(cause, 0) + 1
    return {
        "rejection_count": rejection_count,
        "bypass_count": bypass_count,
        "denials_by_cause": denials_by_cause,
    }


def _event_ts(event: dict) -> datetime | None:
    ts = event.get("ts")
    if not isinstance(ts, str):
        return None
    try:
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _session_start(events: list, transitions: list) -> datetime | None:
    """Earliest timestamp among the session's boundary events and workflow
    transitions, or None when it has none."""
    stamps = [
        ts
        for ts in map(_event_ts, [*events, *transitions])
        if ts is not None
    ]
    return min(stamps) if stamps else None


def _failed_open_by_hook(
    events: list, session_id: str | None, since: datetime | None = None
) -> dict:
    """Per-hook count of `fail-open` events whose `session_id` is `session_id`.

    Pass `None` for events that carry no session. `since` keeps only events
    stamped at or after it. These events are never verdicts:
    `_boundary_summary` ignores them, so denial counts stay put.
    """
    counts: dict = {}
    for e in events:
        if e.get("decision") != "fail-open" or e.get("session_id") != session_id:
            continue
        if since is not None:
            ts = _event_ts(e)
            if ts is None or ts < since:
                continue
        hook = e.get("hook", "unknown")
        counts[hook] = counts.get(hook, 0) + 1
    return counts


def _cost_summary(cwd) -> dict:
    """Best-effort cost section — see module docstring for why this can't be
    a real per-session join today."""
    metrics = _metrics_dir(cwd)
    entries = _read_jsonl(metrics / "cost-metering.jsonl")
    if not entries:
        return {"joinable": False, "reason": "no cost-metering.jsonl entries recorded"}
    latest = entries[-1]
    return {
        "joinable": False,
        "reason": (
            "cost-metering.jsonl is keyed by transcript filename, not "
            "session_id — no reliable join key exists yet"
        ),
        "most_recent_entry": {
            "transcript": latest.get("transcript"),
            "total": latest.get("total"),
        },
    }


def build_report(cwd, session_id: str | None = None) -> dict:
    if not session_id:
        session_id = _most_recent_session_id(cwd)

    metrics = _metrics_dir(cwd)
    events = _read_jsonl(metrics / "boundary-events.jsonl")
    if session_id:
        transitions = workflow_state._read_transitions(
            metrics / "workflow-states.jsonl", session_id
        )
        boundary = _boundary_summary(events, session_id)
        failed_open = _failed_open_by_hook(events, session_id)
        started = _session_start(
            [e for e in events if e.get("session_id") == session_id], transitions
        )
        failed_open_no_session = (
            _failed_open_by_hook(events, None, since=started) if started else {}
        )
    else:
        transitions = []
        boundary = {"rejection_count": 0, "bypass_count": 0, "denials_by_cause": {}}
        failed_open = {}
        failed_open_no_session = _failed_open_by_hook(events, None)

    return {
        "session_id": session_id,
        "current_state": workflow_state.derive_current_state(transitions),
        "dwell_seconds": workflow_state.compute_dwell_times(transitions),
        "rejection_count": boundary["rejection_count"],
        "denials_by_cause": boundary["denials_by_cause"],
        "bypass_count": boundary["bypass_count"],
        "hooks_failed_open": failed_open,
        "hooks_failed_open_no_session": failed_open_no_session,
        "cost": _cost_summary(cwd),
    }


def cmd_report(args) -> int:
    report = build_report(args.cwd, args.session)
    print(json.dumps(report, indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser(
        "report", help="Join boundary/cost/workflow-state streams for one session."
    )
    p.add_argument("--cwd", default=None)
    p.add_argument("--session", default=None)
    p.set_defaults(func=cmd_report)

    parsed = ap.parse_args(argv)
    return parsed.func(parsed)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
