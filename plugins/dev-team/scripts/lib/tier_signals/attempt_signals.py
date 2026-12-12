"""plugins/dev-team/scripts/lib/tier_signals/attempt_signals.py — after-attempt signals.

Every signal here runs when a retry or a later dispatch is decided, so each
raises from the failed attempt's tier (`BASE_FAILED_ATTEMPT`, which falls back
to the start tier when the caller names none).

`schema-invalid` reads `validator.exit`: status 1 is a schema failure; 0 is
valid; any other status (a validator crash) or an unreadable file does not fire.

`gate-failed-twice` counts consecutive `fail` outcome rows (written by
`record-outcome`) for `ctx.run_id`, through the same counter `next-attempt`
uses. A gate is tests or typecheck; either failing makes the attempt fail.

`weak-tests` applies only to a test-writing dispatch: a task type whose last
`:`-separated part is `test-writing`. It fires when `mutation.json` (a
Stryker-shaped report) scores below the break threshold, or when
`mutation-gate.json` records the hook's block (`{"decision": "block"}`). The
threshold is the report's `thresholds.break` when positive, else
`MUTATION_BREAK_DEFAULT`. The score is the reported score (Stryker's own), and
a report with no scored mutants does not fire.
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

VALIDATOR_EXIT_FILE = "validator.exit"
VALIDATOR_EXIT_SCHEMA_INVALID = 1

SCHEMA_INVALID_ID = "schema-invalid"
GATE_FAILED_TWICE_ID = "gate-failed-twice"
WEAK_TESTS_ID = "weak-tests"

MUTATION_REPORT_FILE = "mutation.json"
MUTATION_GATE_FILE = "mutation-gate.json"
MUTATION_GATE_BLOCK = "block"
MUTATION_BREAK_DEFAULT = 60
TEST_WRITING_TASK_TYPE = "test-writing"

CONSECUTIVE_FAILURES = 2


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
        for row in tier_log.read_rows(ctx.root or Path.cwd(), tier_log.KIND_OUTCOME)
        if row["run_id"] == ctx.run_id
    ]
    failed = tier_attempts.consecutive_failed_attempts(outcomes)
    if failed < CONSECUTIVE_FAILURES:
        return None
    return _step_up(GATE_FAILED_TWICE_ID, f"{failed} consecutive failed attempts")


def _break_threshold(report_path: Path) -> float:
    thresholds = mutation_report.load_report(report_path).get("thresholds")
    configured = thresholds.get("break") if isinstance(thresholds, dict) else None
    if (
        isinstance(configured, (int, float))
        and not isinstance(configured, bool)
        and configured > 0
    ):
        return float(configured)
    return float(MUTATION_BREAK_DEFAULT)


def _score_below_break(evidence_dir: Path) -> str | None:
    report_path = evidence_dir / MUTATION_REPORT_FILE
    summary = mutation_report.score_report(report_path)
    if not (summary.killed + summary.survived + summary.timeout + summary.no_coverage):
        return None
    threshold = _break_threshold(report_path)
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
    if ctx.task_type.rsplit(":", 1)[-1] != TEST_WRITING_TASK_TYPE:
        return None
    below = _score_below_break(ctx.evidence_dir)
    if below is not None:
        return _step_up(WEAK_TESTS_ID, below)
    if _gate_blocked(ctx.evidence_dir):
        return _step_up(
            WEAK_TESTS_ID, "mutation gate blocked a test that kills no mutant"
        )
    return None


SIGNALS = [schema_invalid, gate_failed_twice, weak_tests]
