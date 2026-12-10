"""Resolve one trial's outcome from the CLI run, its transcript and the grader.

Precedence when several conditions hold is the declaration order of `Outcome`.
Grading runs only when every earlier check passed. A grader reports the agent's
answer being wrong as a failed verdict. A grader that cannot reach its verdict
for a reason outside the answer (the rubric judge failed) raises
`GraderUnavailableError`, recorded as a judge error; any other error it raises
is a harness fault and propagates.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .path_scrub import scrub_paths
from .process_record import TrialProcessRecord
from .transcript import ParsedTranscript, extract_agent_json
from .trial_metrics import PASSED, TrialMetrics, metrics_for_failure

MAX_MESSAGE_CHARS = 500

Grader = Callable[[dict], tuple[bool, list[str]]]


class Outcome(StrEnum):
    """Trial outcomes, highest precedence first. Values are the artifact's JSON strings."""

    TIMEOUT = "timeout"
    CLI_ERROR = "cli_error"
    TOOL_VIOLATION = "tool_violation"
    PARSE_FAILURE = "parse_failure"
    JUDGE_ERROR = "judge_error"
    GRADED_FAIL = "graded_fail"
    PASS = "pass"


# Infrastructure failures, as opposed to the agent's answer being wrong.
INFRA_OUTCOMES = frozenset({Outcome.CLI_ERROR, Outcome.TIMEOUT, Outcome.JUDGE_ERROR})
# Outcomes in which the grader reached a verdict on the answer.
GRADED_OUTCOMES = frozenset({Outcome.PASS, Outcome.GRADED_FAIL})


class TrialKind(StrEnum):
    """What one trial came to, for the cases a lens is judged on."""

    MATCH = "match"
    MISS = "miss"
    HARNESS_ERROR = "harness_error"


def trial_kind(outcome: Outcome) -> TrialKind:
    """A graded pass is a match and any other graded outcome a miss.

    A trial with no gradeable output is a harness error, never a miss.
    """
    if outcome not in GRADED_OUTCOMES:
        return TrialKind.HARNESS_ERROR
    return TrialKind.MATCH if outcome is Outcome.PASS else TrialKind.MISS


class GraderUnavailableError(RuntimeError):
    """The grader could not judge the answer for a reason outside the answer."""


@dataclass(frozen=True)
class TrialResult:
    outcome: Outcome
    reported_cost_usd: float
    model_id: str | None
    model_id_note: str | None
    grader_messages: tuple[str, ...]
    error: str | None
    session_config: dict | None = None
    # False when the stream reported no usable cost; `reported_cost_usd` is then 0.0, not a measurement.
    cost_reported: bool = True
    # What the rubric judge reported for grading this trial; None when no judge ran or it reported none.
    judge_cost_usd: float | None = None
    # True when a rubric judge ran for this trial, whether or not it reported a cost or a verdict.
    judged: bool = False
    # How many issues the agent's JSON listed; `None` when no JSON was graded.
    reported_issue_count: int | None = None
    # Recall, verdict and cap results sorted from the grader's full messages; `None` when no answer was graded.
    metrics: TrialMetrics | None = None
    # Seconds the trial's process took, staging to grading input; 0.0 when no clock was read.
    wall_clock_s: float = 0.0
    # Severity of the agent's finding that satisfied the expected one; `None` unless a `finding_ids` entry was matched and the finding named one.
    matched_severity: str | None = None


def resolve_outcome(
    record: TrialProcessRecord,
    parsed: ParsedTranscript,
    enabled_tools: Collection[str],
    grader: Grader,
    *,
    snapshot_dir: Path | None = None,
    requires_agent_json: bool = True,
    fail_on_permission_denials: bool = False,
) -> TrialResult:
    """Apply the outcome precedence; `grader` is called only if all else passed.

    `snapshot_dir`, the run's frozen-inputs directory, is replaced by a placeholder
    in the recorded error, as the trial's staging directory is. With
    `requires_agent_json` false, an answer with no JSON object is still graded
    (the grader gets an empty dict), for graders that judge the sandbox or the
    answer's prose instead of its JSON. A record with a `workspace_error` (the
    agent swapped or locked its working copy) is a tool violation. With
    `fail_on_permission_denials`, a
    trial the CLI denied any tool call is a tool violation, so a sandboxed
    trial's denials surface instead of passing unnoticed.
    """
    outcome, error, messages = _decide(
        record,
        parsed,
        enabled_tools,
        grader,
        requires_agent_json,
        fail_on_permission_denials,
    )
    return TrialResult(
        outcome=outcome,
        reported_cost_usd=parsed.cost_usd or 0.0,
        model_id=parsed.model_id,
        model_id_note=parsed.model_id_note,
        grader_messages=_truncate_messages(messages),
        error=(
            _truncate(scrub_paths(error, record.cwd, snapshot_dir))
            if error is not None
            else None
        ),
        session_config=parsed.session_config,
        cost_reported=parsed.cost_usd is not None,
        reported_issue_count=(
            _issue_count(parsed)
            if outcome in (Outcome.GRADED_FAIL, Outcome.PASS)
            else None
        ),
        metrics=_metrics(outcome, messages),
    )


def _metrics(outcome: Outcome, messages: list[str]) -> TrialMetrics | None:
    if outcome is Outcome.PASS:
        return PASSED
    if outcome is Outcome.GRADED_FAIL:
        return metrics_for_failure(messages)
    return None


def _issue_count(parsed: ParsedTranscript) -> int:
    """The number of issues in the graded agent JSON; a missing list counts as 0."""
    agent_json = extract_agent_json(parsed.result_text) or {}
    issues = agent_json.get("issues")
    return len(issues) if isinstance(issues, list) else 0


def _decide(
    record: TrialProcessRecord,
    parsed: ParsedTranscript,
    enabled_tools: Collection[str],
    grader: Grader,
    requires_agent_json: bool,
    fail_on_permission_denials: bool = False,
) -> tuple[Outcome, str | None, list[str]]:
    if record.timed_out:
        return Outcome.TIMEOUT, _timeout_error(record), []
    cli_error = _cli_error(record, parsed)
    if cli_error is not None:
        return Outcome.CLI_ERROR, cli_error, []
    violations = sorted(set(parsed.called_tool_names) - set(enabled_tools))
    if violations:
        return (
            Outcome.TOOL_VIOLATION,
            f"tools outside the enabled set: {', '.join(violations)}",
            [],
        )
    if record.workspace_error is not None:
        return Outcome.TOOL_VIOLATION, record.workspace_error, []
    if fail_on_permission_denials and parsed.permission_denial_count:
        return (
            Outcome.TOOL_VIOLATION,
            f"the CLI denied {parsed.permission_denial_count} tool call(s) in the sandbox",
            [],
        )
    agent_json = extract_agent_json(parsed.result_text)
    if agent_json is None and requires_agent_json:
        return Outcome.PARSE_FAILURE, "no JSON object in the result text", []
    return _grade(agent_json or {}, grader)


def _grade(agent_json: dict, grader: Grader) -> tuple[Outcome, str | None, list[str]]:
    try:
        passed, messages = grader(agent_json)
    except GraderUnavailableError as error:
        return Outcome.JUDGE_ERROR, str(error), []
    if not passed:
        return Outcome.GRADED_FAIL, None, messages
    return Outcome.PASS, None, []


def _timeout_error(record: TrialProcessRecord) -> str:
    """The time-limit notice, with whatever the killed process had written to stderr."""
    notice = "trial exceeded the time limit"
    detail = record.stderr.strip()
    return f"{notice}: {detail}" if detail else notice


def _cli_error(record: TrialProcessRecord, parsed: ParsedTranscript) -> str | None:
    if record.exit_code != 0:
        summary = f"exit code {record.exit_code}"
        detail = record.stderr.strip() or parsed.result_text
        return f"{summary}: {detail}" if detail else summary
    if parsed.is_error:
        return parsed.result_text or "result event reported is_error"
    if not parsed.has_result:
        return "no result event in stream"
    return None


def _truncate(text: str, limit: int = MAX_MESSAGE_CHARS) -> str:
    return text[:limit]


def _truncate_messages(messages: list[str]) -> tuple[str, ...]:
    """Keep messages in order until their combined length reaches the cap."""
    kept: list[str] = []
    remaining = MAX_MESSAGE_CHARS
    for message in messages:
        if remaining <= 0:
            break
        kept.append(_truncate(message, remaining))
        remaining -= len(kept[-1])
    return tuple(kept)
