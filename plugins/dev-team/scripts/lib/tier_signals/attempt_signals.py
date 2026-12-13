"""plugins/dev-team/scripts/lib/tier_signals/attempt_signals.py — after-attempt signals.

Every signal here runs when a retry or a later dispatch is decided, so each
raises from the failed attempt's tier (`BASE_FAILED_ATTEMPT`, which falls back
to the start tier when the caller names none).

`schema-invalid` reads `validator.exit`: status 1 is a schema failure; 0 is
valid; any other status (a validator crash) or an unreadable file does not fire.

`gate-failed-twice` counts consecutive `fail` outcome rows (written by
`record-outcome`) for `ctx.run_id` and `ctx.task_type`, through the same
counter `next-attempt` uses. A gate is tests or typecheck; either failing makes
the attempt fail.

`weak-tests` applies only to a test-writing dispatch: a task type whose last
`:`-separated part is `test-writing`. It fires when `mutation.json` (a
Stryker-shaped report) scores below the break threshold, or when
`mutation-gate.json` records the hook's block (`{"decision": "block"}`). The
threshold is the report's `thresholds.break` when positive, else
`MUTATION_BREAK_THRESHOLD`. The score is the reported score (Stryker's own), and
a report with no scored mutants does not fire.

`tool-errors` and `stall` read `recorder.json`: `{"failed_calls": <int>,
"edits_by_file": {<path>: <int>}, "no_change_turns": <int>}` (the recorder's
counts for the attempt just finished). `tool-errors` fires at `TOOL_ERRORS_THRESHOLD`
failed tool calls. `stall` fires when one file is edited `STALL_EDITS_THRESHOLD` times or
the attempt has `STALL_TURNS_THRESHOLD` turns with no file change. A missing or malformed
file does not fire.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import tier_attempts
import tier_log
from tier_signals import contract

_MUTATION_SCRIPTS = (
    Path(__file__).resolve().parents[3] / "skills" / "mutation-testing" / "scripts"
)
if str(_MUTATION_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_MUTATION_SCRIPTS))

import mutation_report

# --- Constants ---------------------------------------------------------------
# Signal ids
SCHEMA_INVALID_ID = "schema-invalid"
GATE_FAILED_TWICE_ID = "gate-failed-twice"
WEAK_TESTS_ID = "weak-tests"
TOOL_ERRORS_ID = "tool-errors"
STALL_ID = "stall"

# Thresholds
CONSECUTIVE_FAILURES_THRESHOLD = 2
MUTATION_BREAK_THRESHOLD = 60
TOOL_ERRORS_THRESHOLD = 5
STALL_EDITS_THRESHOLD = 3
STALL_TURNS_THRESHOLD = 8

# Evidence file names and values
VALIDATOR_EXIT_FILE = "validator.exit"
VALIDATOR_EXIT_SCHEMA_INVALID = 1
MUTATION_REPORT_FILE = "mutation.json"
MUTATION_GATE_FILE = "mutation-gate.json"
MUTATION_GATE_BLOCK = "block"


def _read_exit_status(evidence_dir: Path) -> int | None:
    try:
        return int(
            (evidence_dir / VALIDATOR_EXIT_FILE).read_text(encoding="utf-8").strip()
        )
    except (OSError, ValueError):
        return None


def _step_up(signal_id: str, evidence: str) -> contract.Result:
    return contract.Result(
        signal_id, contract.KIND_STEP, contract.BASE_FAILED_ATTEMPT, None, evidence
    )


def schema_invalid(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when the validator rejected the attempt's output."""
    status = _read_exit_status(ctx.evidence_dir)
    if status != VALIDATOR_EXIT_SCHEMA_INVALID:
        return None
    return _step_up(SCHEMA_INVALID_ID, f"validator exit status {status}")


def gate_failed_twice(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when this run's last two attempts both failed."""
    outcomes = [
        row
        for row in tier_log.read_rows(ctx.root, tier_log.KIND_OUTCOME)
        if row["run_id"] == ctx.run_id and row["task_type"] == ctx.task_type
    ]
    failed = tier_attempts.consecutive_failed_attempts(outcomes)
    if failed < CONSECUTIVE_FAILURES_THRESHOLD:
        return None
    return _step_up(GATE_FAILED_TWICE_ID, f"{failed} consecutive failed attempts")


def _break_threshold(report: dict) -> float:
    thresholds = report.get("thresholds")
    configured = thresholds.get("break") if isinstance(thresholds, dict) else None
    if (
        isinstance(configured, (int, float))
        and not isinstance(configured, bool)
        and configured > 0
    ):
        return float(configured)
    return float(MUTATION_BREAK_THRESHOLD)


def _score_below_break(evidence_dir: Path) -> str | None:
    report = mutation_report.load_report(evidence_dir / MUTATION_REPORT_FILE)
    summary = mutation_report.score_data(report)
    if not (summary.killed + summary.survived + summary.timeout + summary.no_coverage):
        return None
    threshold = _break_threshold(report)
    if summary.reported_score >= threshold:
        return None
    return f"mutation score {summary.reported_score:.1f} below break threshold {threshold:g}"


def _gate_blocked(evidence_dir: Path) -> bool:
    try:
        record = json.loads(
            (evidence_dir / MUTATION_GATE_FILE).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return False
    return isinstance(record, dict) and record.get("decision") == MUTATION_GATE_BLOCK


def weak_tests(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when a test-writing dispatch left tests that kill too few mutants."""
    if contract.task_kind(ctx.task_type) != contract.TEST_WRITING_TASK_TYPE:
        return None
    below = _score_below_break(ctx.evidence_dir)
    if below is not None:
        return _step_up(WEAK_TESTS_ID, below)
    if _gate_blocked(ctx.evidence_dir):
        return _step_up(
            WEAK_TESTS_ID, "mutation gate blocked a test that kills no mutant"
        )
    return None


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _read_recorder(evidence_dir: Path) -> dict:
    try:
        record = json.loads(
            (evidence_dir / contract.RECORDER_FILE).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def tool_errors(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when the attempt's tool calls failed `TOOL_ERRORS_THRESHOLD` times."""
    failed = _count(_read_recorder(ctx.evidence_dir).get("failed_calls"))
    if failed < TOOL_ERRORS_THRESHOLD:
        return None
    return _step_up(TOOL_ERRORS_ID, f"{failed} failed tool calls")


def stall(ctx: contract.Ctx) -> contract.Result | None:
    """One tier up when one file was edited over and over, or turns changed nothing."""
    record = _read_recorder(ctx.evidence_dir)
    edits = record.get("edits_by_file")
    most_edited = max(
        (_count(n) for n in edits.values()) if isinstance(edits, dict) else (),
        default=0,
    )
    idle_turns = _count(record.get("no_change_turns"))
    if most_edited >= STALL_EDITS_THRESHOLD:
        return _step_up(STALL_ID, f"one file edited {most_edited} times")
    if idle_turns >= STALL_TURNS_THRESHOLD:
        return _step_up(STALL_ID, f"{idle_turns} turns with no file change")
    return None


SIGNALS = [schema_invalid, gate_failed_twice, weak_tests, tool_errors, stall]
