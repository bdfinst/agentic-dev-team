"""Run report shows hooks that failed open without counting them as verdicts.

Covers plans/hook-reliability.md Step 3.3 (AC-fail-visible, AC-fail-counts):
  - per-hook counts of `fail-open` boundary events,
  - events with no session_id are counted and listed apart from the session's,
  - empty stream gives empty dicts,
  - denial counts and the review gate result are identical with and without
    fail-open rows,
  - the run-report skill renders the new fields and the harness audit names
    them.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN_DIR = _REPO_ROOT / "plugins" / "dev-team"
_LIB_DIR = _PLUGIN_DIR / "hooks" / "lib"

if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import hook_runner  # type: ignore[import-not-found]
import review_gate_corroboration as rgc  # type: ignore[import-not-found]
import run_report  # type: ignore[import-not-found]

_SESSION = "sess-1"
_ANCHOR = "2026-01-01T12:00:00Z"
_WINDOW = 1800
_HASH = "test-subject-hash-123"


def _write_events(tmp_path: Path, events: list) -> None:
    log = tmp_path / ".claude" / "metrics" / "boundary-events.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def _event(
    decision: str,
    hook: str,
    rule: str,
    session_id: str | None = _SESSION,
    ts: str = "2026-01-01T11:55:00Z",
) -> dict:
    event = {
        "ts": ts,
        "hook": hook,
        "tool": "Write",
        "decision": decision,
        "matched_rule": rule,
        "plugin_version": "0.0.0",
    }
    if session_id is not None:
        event["session_id"] = session_id
    return event


def _fail_open(
    hook: str, session_id: str | None = _SESSION, ts: str = "2026-01-01T11:55:00Z"
) -> dict:
    return _event("fail-open", hook, "OSError", session_id, ts)


def _write_transitions(tmp_path: Path, transitions: list) -> None:
    log = tmp_path / ".claude" / "metrics" / "workflow-states.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(json.dumps(t) + "\n" for t in transitions), encoding="utf-8")


def _verdicts(report: dict) -> dict:
    return {
        key: report[key]
        for key in ("rejection_count", "bypass_count", "denials_by_cause")
    }


def test_counts_failures_per_hook(tmp_path: Path) -> None:
    _write_events(
        tmp_path,
        [
            _event("block", "destructive_guard", "force-push"),
            _event("warn", "post_lint", "lint"),
            _fail_open("pre_tool_guard"),
            _fail_open("pre_tool_guard"),
            _fail_open("post_lint"),
        ],
    )
    report = run_report.build_report(tmp_path, _SESSION)
    assert report["hooks_failed_open"] == {"pre_tool_guard": 2, "post_lint": 1}


def test_failures_from_another_session_are_not_listed(tmp_path: Path) -> None:
    _write_events(tmp_path, [_fail_open("pre_tool_guard", "other-session")])
    report = run_report.build_report(tmp_path, _SESSION)
    assert report["hooks_failed_open"] == {}
    assert report["hooks_failed_open_no_session"] == {}


def test_sessionless_failures_are_counted_and_listed_apart(tmp_path: Path) -> None:
    _write_events(
        tmp_path,
        [
            _fail_open("pre_tool_guard"),
            _fail_open("pre_tool_guard", session_id=None),
            _fail_open("post_lint", session_id=None),
        ],
    )
    report = run_report.build_report(tmp_path, _SESSION)
    assert report["hooks_failed_open"] == {"pre_tool_guard": 1}
    assert report["hooks_failed_open_no_session"] == {
        "pre_tool_guard": 1,
        "post_lint": 1,
    }


def test_sessionless_failures_appear_when_no_session_resolves(tmp_path: Path) -> None:
    _write_events(tmp_path, [_fail_open("post_lint", session_id=None)])
    report = run_report.build_report(tmp_path)
    assert report["session_id"] is None
    assert report["hooks_failed_open"] == {}
    assert report["hooks_failed_open_no_session"] == {"post_lint": 1}


def test_sessionless_failures_from_before_the_session_are_not_listed(
    tmp_path: Path,
) -> None:
    _write_events(
        tmp_path,
        [
            _fail_open("pre_tool_guard", None, ts="2026-01-01T09:00:00Z"),
            _event("warn", "post_lint", "lint", ts="2026-01-01T11:00:00Z"),
            _fail_open("post_lint", None, ts="2026-01-01T11:30:00Z"),
        ],
    )
    report = run_report.build_report(tmp_path, _SESSION)
    assert report["hooks_failed_open_no_session"] == {"post_lint": 1}


def test_a_sessionless_failure_at_the_session_start_is_listed(tmp_path: Path) -> None:
    _write_events(
        tmp_path,
        [
            _event("warn", "post_lint", "lint", ts="2026-01-01T11:00:00Z"),
            _fail_open("post_lint", None, ts="2026-01-01T11:00:00Z"),
        ],
    )
    report = run_report.build_report(tmp_path, _SESSION)
    assert report["hooks_failed_open_no_session"] == {"post_lint": 1}


def test_the_session_start_can_come_from_the_workflow_stream(tmp_path: Path) -> None:
    _write_events(
        tmp_path,
        [
            _fail_open("pre_tool_guard", None, ts="2026-01-01T09:00:00Z"),
            _fail_open("post_lint", None, ts="2026-01-01T10:30:00Z"),
            _event("warn", "post_lint", "lint", ts="2026-01-01T11:00:00Z"),
        ],
    )
    _write_transitions(
        tmp_path,
        [
            {
                "ts": "2026-01-01T10:00:00Z",
                "session_id": _SESSION,
                "workflow": "ship",
                "prior_state": None,
                "new_state": "SPEC",
            }
        ],
    )
    report = run_report.build_report(tmp_path, _SESSION)
    assert report["hooks_failed_open_no_session"] == {"post_lint": 1}


def test_a_session_with_no_events_lists_no_sessionless_failures(
    tmp_path: Path,
) -> None:
    _write_events(tmp_path, [_fail_open("pre_tool_guard", None)])
    report = run_report.build_report(tmp_path, "session-with-no-events")
    assert report["hooks_failed_open_no_session"] == {}


def test_empty_stream_has_no_failures(tmp_path: Path) -> None:
    report = run_report.build_report(tmp_path, _SESSION)
    assert report["hooks_failed_open"] == {}
    assert report["hooks_failed_open_no_session"] == {}


def test_fail_open_rows_do_not_change_denial_counts(tmp_path: Path) -> None:
    verdict_events = [
        _event("block", "destructive_guard", "force-push"),
        _event("warn", "post_lint", "lint"),
        _event("bypass", "destructive_guard", "force-push"),
    ]
    _write_events(tmp_path, verdict_events)
    without = run_report.build_report(tmp_path, _SESSION)

    _write_events(
        tmp_path,
        [
            *verdict_events,
            _fail_open("destructive_guard"),
            _fail_open("destructive_guard", None),
        ],
    )
    with_rows = run_report.build_report(tmp_path, _SESSION)

    assert _verdicts(with_rows) == _verdicts(without)
    assert with_rows["rejection_count"] == 1
    assert "OSError" not in with_rows["denials_by_cause"]


def test_fail_open_rows_do_not_change_review_gate_result(tmp_path: Path) -> None:
    ledger = [
        {
            "ts": "2026-01-01T11:50:00Z",
            "hook": "agent_dispatch_ledger",
            "tool": "Agent",
            "decision": "record",
            "matched_rule": "security-review",
            "plugin_version": "0.0.0",
            "subject_hash": _HASH,
        },
    ]
    _write_events(tmp_path, ledger)
    without = rgc.evaluate(tmp_path, _ANCHOR, _WINDOW, _HASH)
    assert without.agents_in_window == {"security-review"}

    failures = [_fail_open("pre_pr_review"), _fail_open("pre_pr_review", None)]
    for failure in failures:
        failure["subject_hash"] = _HASH
    _write_events(tmp_path, ledger + failures)
    assert rgc.evaluate(tmp_path, _ANCHOR, _WINDOW, _HASH) == without


def _backticked(skill: str) -> set[str]:
    text = (_PLUGIN_DIR / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    return set(re.findall(r"`([^`\n]+)`", text))


def test_run_report_skill_renders_failed_open_fields(tmp_path: Path) -> None:
    report = run_report.build_report(tmp_path, _SESSION)
    failed_open_keys = {key for key in report if "failed_open" in key}
    assert failed_open_keys
    assert failed_open_keys <= _backticked("run-report")


def test_harness_audit_names_failed_open_values(tmp_path: Path) -> None:
    report = run_report.build_report(tmp_path, _SESSION)
    named = _backticked("harness-audit")
    assert hook_runner.DECISION in named
    assert "hooks_failed_open" in report
    assert "hooks_failed_open" in named
