"""Run one agent against one fixture in isolation and return its native JSON.

The live eval gate dispatches each (agent, fixture) pair through `dispatch_pair`:
a private staged cwd that holds only the fixture under its opaque name, no
answer key in reach, the agent's own model, effort, tools and system prompt. The
agent's JSON is returned as the agent printed it, for the grader to judge; a
failure to obtain it is returned as a class, never raised.

Reuses the trial harness read-only: `runner.run_trial` stages and runs,
`transcript.parse_stream` and `outcome.resolve_outcome` classify.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import invocation, runner, transcript
from .agent_file import load_agent_file
from .agent_spec import build_agent_spec
from .arm import BASELINE_LABEL, Arm
from .outcome import Outcome, resolve_outcome
from .paths import EvalPaths, SnapshotPaths
from .tools import resolve_tool_profile

# The one place a trial outcome becomes a harness-error class. `PASS` has no
# entry: it carries the agent's native JSON instead of an error.
CLASS_TIMEOUT = "timeout"
CLASS_DISPATCH_ERROR = "dispatch_error"
CLASS_PARSE_FAILURE = "parse_failure"
OUTCOME_CLASS = {
    Outcome.TIMEOUT: CLASS_TIMEOUT,
    Outcome.CLI_ERROR: CLASS_DISPATCH_ERROR,
    Outcome.TOOL_VIOLATION: CLASS_DISPATCH_ERROR,
    Outcome.PARSE_FAILURE: CLASS_PARSE_FAILURE,
}


@dataclass(frozen=True)
class PairResult:
    """The agent's native JSON, or the class and detail of why there is none."""

    native: dict | None = None
    error_class: str | None = None
    detail: str | None = None


def _accept_any(_agent_json: dict) -> tuple[bool, list[str]]:
    """Grade nothing: whether the JSON is right is the grader's decision, later."""
    return True, []


def dispatch_pair(
    fixture: Path,
    agent: str,
    task: str | None,
    claude_bin: str,
    timeout: float,
    paths: EvalPaths,
) -> PairResult:
    """Run `agent` once on `fixture` and return its parsed JSON or a classed error.

    `task` is the fixture's own prompt (`{fixture}` becomes the staged name).
    A JSON object missing contract fields is returned unchanged.

    Raises:
        UnknownAgentError, AgentFrontmatterError, WriteCapableAgentError: the
            agent cannot be set up; nothing was run.
    """
    agent_file = load_agent_file(agent, paths.agents_dir)
    spec = build_agent_spec(agent, agent_file)
    config = invocation.TrialConfig(
        arm=Arm(
            label=BASELINE_LABEL,
            model=spec.model,
            effort=spec.effort,
            system_prompt=spec.system_prompt,
            prompt_source=str(spec.prompt_source),
        ),
        profile=resolve_tool_profile(agent, agent_file.frontmatter),
        snapshot_paths=SnapshotPaths(
            expected_dir=paths.expected_dir,
            fixtures_dir=paths.fixtures_dir,
            plugin_root=paths.plugin_root,
        ),
        claude_bin=claude_bin,
        task=task,
    )
    record = runner.run_trial(fixture, config, timeout)
    parsed = transcript.parse_stream(record.stdout)
    result = resolve_outcome(record, parsed, config.profile.enabled_tools, _accept_any)
    if result.outcome is Outcome.PASS:
        return PairResult(native=transcript.extract_agent_json(parsed.result_text))
    return PairResult(error_class=OUTCOME_CLASS[result.outcome], detail=result.error)
