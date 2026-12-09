"""Plan a run: validate everything that can be checked before spending, then reserve the artifact.

Planning takes plain values, not parsed command-line arguments, so it can be
driven from tests and from other callers.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import artifact_store, external, interrupts, paths
from .agent_file import (
    AgentFrontmatterError,
    UnknownAgentError,
    list_agent_names,
    load_agent_file,
)
from .agent_spec import AgentSpec, build_agent_spec
from .answer_key import repo_answer_key_paths
from .arm import BASELINE_LABEL, CANDIDATE_LABEL, Arm
from .check_jail import CheckJail, find_working_jail
from .errors import UsageError
from .estimate import require_rates
from .fixtures import ResolvedFixture, resolve_fixtures
from .grader_config import (
    DEFAULT_GRADING,
    REGISTRY_GRADERS,
    AgentGrading,
    GraderKind,
    resolve_agent_grading,
)
from .grading import check_expected_entries
from .judge_tier import check_judge_tier
from .paths import EvalPaths
from .run_id import make_run_id
from .run_types import RunMetadata
from .snapshot import InputSnapshot, take_snapshot
from .stress_arms import Axis, stress_arms
from .tools import ToolProfile, WriteCapableAgentError, resolve_tool_profile

AGENT_ERROR_FIX_HINTS = {
    WriteCapableAgentError: " Choose an agent whose tools are limited to Read, Grep and Glob, "
    "or mark it `sandbox: true` in evals/model-effort/graders.json.",
    AgentFrontmatterError: " Fix the agent file's frontmatter; the baseline arm needs `model:` and `effort:`.",
}


@dataclass(frozen=True)
class RunPlan:
    agent: str
    arms: tuple[Arm, ...]
    profile: ToolProfile
    snapshot: InputSnapshot
    metadata: RunMetadata
    artifact_path: Path
    grading: AgentGrading = DEFAULT_GRADING
    # The `--agents` JSON that answers a dispatch-graded agent's dispatches.
    stub_agents: str | None = None
    # How the fixtures' test commands are jailed; None with test commands means
    # the operator allowed them to run unjailed.
    check_jail: CheckJail | None = None
    # The repo's own copies of the answer key (git directory, every checkout's
    # `evals/expected`), denied to a sandboxed trial; empty for other runs.
    answer_key_paths: tuple[Path, ...] = ()
    # True for a stress-matrix run: current, step-down and step-up arms, and a verdict.
    stress: bool = False

    @property
    def fixtures(self) -> tuple[ResolvedFixture, ...]:
        """The fixtures to run, as paths into the plan's snapshot."""
        return self.snapshot.fixtures


@contextmanager
def plan_run(
    agent: str,
    *,
    candidate_model: str | None,
    candidate_effort: str | None,
    fixture_stems: list[str] | None,
    runs_dir: Path,
    now: datetime,
    rng,
    git_sha: str | None,
    eval_paths: EvalPaths,
    allow_unjailed_checks: bool = False,
    find_check_jail: Callable[[], CheckJail | None] = find_working_jail,
    find_answer_key_paths: Callable[[], tuple[Path, ...]] = repo_answer_key_paths,
    stress_axis: Axis | None = None,
    pricing_table: dict | None = None,
) -> Iterator[RunPlan]:
    """Yield the plan, with the artifact path reserved; the reservation is the last step.

    The candidate arm takes `candidate_model`/`candidate_effort`, each defaulting
    to the baseline (frontmatter) value. With `stress_axis`, there is no
    candidate: the arms are the frontmatter tier, one step down and one step up
    on that axis, or on the other ladder when that axis has no rung left
    (`stress_arms`), and the run ID names the frontmatter tier. The baseline's
    frontmatter values and any
    explicit candidate values are checked against the agent contract before the
    run ID, which names the artifact file, is built from them. `rng` needs
    `getrandbits`. `eval_paths` names the directories the agent file, expected
    entries, fixtures and knowledge are read from. With `pricing_table`, a model
    it has no rate for is refused before the inputs are copied.

    The grader and the environment scrub the trials use are loaded here, so the
    ones in place at approval are the ones every trial uses.

    The fixtures, their expected entries and the knowledge directory are copied
    into `plan.snapshot`. Leaving the `with` removes the snapshot and an artifact
    placeholder still empty. The interrupt signals are held while the plan's
    resources are made and while they are released, so a signal never leaves a
    partial copy or a stray placeholder behind: it is delivered once that step is done.

    Raises:
        UsageError: a script the trials rely on cannot be loaded or no longer fits;
            the agent is unknown, write-capable or has unusable
            frontmatter (a missing or invalid `model:` or `effort:` included); a
            candidate value is invalid or leaves the candidate identical to the
            baseline; fixtures cannot be resolved or copied; an expected entry
            makes the grader raise on a well-formed answer; a model has no rate in
            `pricing_table`; or the artifact
            path is unavailable.
    """
    _load_external_scripts()
    grading = resolve_agent_grading(agent, eval_paths.grader_map)
    agent_spec, profile = _load_agent(agent, eval_paths.agents_dir, grading)
    _refuse_invalid_values(
        agent_spec.model,
        agent_spec.effort,
        model_label=f"agent {agent!r} frontmatter `model:`",
        effort_label=f"agent {agent!r} frontmatter `effort:`",
    )
    validate_candidate(candidate_model, candidate_effort)
    if stress_axis is not None and (candidate_model or candidate_effort):
        raise UsageError(
            "--stress picks its own arms (one step down and one step up from the "
            "frontmatter tier): drop --model and --effort"
        )
    fixtures = resolve_fixtures(
        agent, fixture_stems, eval_paths.expected_dir, eval_paths.fixtures_dir
    )
    _refuse_fixtures_the_grader_cannot_use(agent, grading, fixtures)
    _check_expected_entries(agent, fixtures, eval_paths)
    arms = tuple(
        arm.with_default_prompt(
            agent_spec.system_prompt, _relative_to_repo(agent_spec.prompt_source)
        )
        for arm in _arms_for(
            agent, agent_spec, candidate_model, candidate_effort, stress_axis
        )
    )
    named = arms[0] if stress_axis is not None else arms[-1]
    if grading.judge is not None:
        check_judge_tier(grading.judge, [arm.model for arm in arms])
    if pricing_table is not None:
        require_rates(arms, grading.judge, pricing_table)
    stub_agents = (
        build_stub_agents(list_agent_names(eval_paths.agents_dir))
        if grading.kind is GraderKind.DISPATCH_SET
        else None
    )
    jail = _check_jail_for(fixtures, allow_unjailed_checks, find_check_jail)
    answer_key_paths = find_answer_key_paths() if grading.sandbox else ()
    run_id = make_run_id(now, agent, named.model, named.effort, rng)
    owned = ExitStack()
    try:
        with interrupts.held_signals():
            try:
                snapshot = take_snapshot(eval_paths, fixtures)
            except OSError as error:
                raise UsageError(
                    f"cannot copy the run's inputs (fixtures, expected entries, knowledge) "
                    f"to a temp directory: {error}"
                ) from error
            owned.callback(snapshot.remove)
            artifact_path = artifact_store.reserve_artifact_path(runs_dir, run_id)
            owned.enter_context(artifact_store.release_if_unwritten(artifact_path))
            planned = RunPlan(
                agent=agent,
                arms=arms,
                profile=profile,
                snapshot=snapshot,
                metadata=RunMetadata(
                    run_id=run_id,
                    created=now,
                    git_sha=git_sha,
                    agent=agent,
                    knowledge_dir=_relative_to_repo(eval_paths.knowledge_dir),
                ),
                artifact_path=artifact_path,
                grading=grading,
                stub_agents=stub_agents,
                check_jail=jail,
                answer_key_paths=answer_key_paths,
                stress=stress_axis is not None,
            )
        yield planned
    finally:
        with interrupts.held_signals():
            owned.close()


def _arms_for(
    agent: str,
    agent_spec: AgentSpec,
    candidate_model: str | None,
    candidate_effort: str | None,
    stress_axis: Axis | None,
) -> tuple[Arm, ...]:
    if stress_axis is not None:
        arms = stress_arms(agent_spec.model, agent_spec.effort, stress_axis)
        if len(arms) == 1:
            raise UsageError(
                f"agent {agent!r} at {agent_spec.model}/{agent_spec.effort} "
                "has no step down or up on the model or effort ladder"
            )
        return arms
    baseline = Arm(BASELINE_LABEL, agent_spec.model, agent_spec.effort)
    candidate = Arm(
        CANDIDATE_LABEL,
        candidate_model or baseline.model,
        candidate_effort or baseline.effort,
    )
    _refuse_identical_arms(baseline, candidate)
    return baseline, candidate


def _refuse_fixtures_the_grader_cannot_use(
    agent: str, grading: AgentGrading, fixtures: list[ResolvedFixture]
) -> None:
    accepted = REGISTRY_GRADERS[grading.kind]
    mismatched = [
        f"{fixture.stem} ({fixture.grader})"
        for fixture in fixtures
        if fixture.grader not in accepted
    ]
    if mismatched:
        raise UsageError(
            f"agent {agent!r} is graded {grading.kind.value} by "
            "evals/model-effort/graders.json, but fixture "
            f"{', '.join(mismatched)} names a different grader in its expected entry: "
            f"use one of {', '.join(sorted(accepted))}, or fix the grader map"
        )
    if grading.kind is not GraderKind.TESTS_PASS:
        return
    untested = [fixture.stem for fixture in fixtures if not fixture.test_commands]
    if untested:
        raise UsageError(
            f"agent {agent!r} is graded by tests passing, but fixture "
            f"{', '.join(untested)} declares no testCommands in its expected entry: add them"
        )


def _check_expected_entries(
    agent: str, fixtures: list[ResolvedFixture], eval_paths: EvalPaths
) -> None:
    try:
        check_expected_entries(
            agent, [fixture.stem for fixture in fixtures], eval_paths.expected_dir
        )
    except (ImportError, OSError) as error:
        raise UsageError(
            f"cannot check the fixtures' expected entries with the grader: {error}. "
            "Restore the grader or the entries, or update the harness to match"
        ) from error


def _check_jail_for(
    fixtures: list[ResolvedFixture],
    allow_unjailed: bool,
    find_check_jail: Callable[[], CheckJail | None],
) -> CheckJail | None:
    """The jail for the fixtures' test commands; None when none run or the operator allowed it."""
    if not any(fixture.test_commands for fixture in fixtures):
        return None
    jail = find_check_jail()
    if jail is None and not allow_unjailed:
        raise UsageError(
            "the fixtures' test commands run code the agent wrote, and no working jail "
            "(sandbox-exec on macOS, bwrap on Linux) was found: install bubblewrap, or "
            "pass --allow-unjailed-checks to run them unjailed on a disposable machine"
        )
    return jail


def _load_external_scripts() -> None:
    try:
        external.load_for_run()
    except (ImportError, OSError, SyntaxError) as error:
        raise UsageError(
            f"cannot load a script the trials rely on: {error}. "
            "Restore it, or update the harness to match it"
        ) from error


def _refuse_identical_arms(baseline: Arm, candidate: Arm) -> None:
    if (candidate.model, candidate.effort) == (baseline.model, baseline.effort):
        raise UsageError(
            f"the candidate arm (model {candidate.model}, effort {candidate.effort}) "
            "is identical to the agent's frontmatter, so there is nothing to compare: "
            "pass a different --model or --effort"
        )


def validate_candidate(model: str | None, effort: str | None) -> None:
    """Check explicit candidate values against the agent contract's enums.

    Raises:
        UsageError: a value is not in the contract, or the contract is unreadable.
    """
    if model is None and effort is None:
        return
    _refuse_invalid_values(
        model,
        effort,
        model_label="candidate --model",
        effort_label="candidate --effort",
    )


def _refuse_invalid_values(
    model: str | None, effort: str | None, *, model_label: str, effort_label: str
) -> None:
    """Refuse a model or effort outside the agent contract; `None` is skipped.

    Raises:
        UsageError: a value is not in the contract, or the contract is unreadable.
    """
    try:
        enums = external.contract_enums()
        if enums is None:
            raise UsageError(
                "cannot read the agent contract (plugins/marketplace-dev/knowledge/"
                "agent-contract.json) to validate model and effort values: "
                "restore the file"
            )
        models, efforts = enums
        model_valid = model is None or external.model_is_valid(model, models)
    except external.ExternalContractError as error:
        raise UsageError(
            f"the agent contract no longer has the shape the harness reads: {error}. "
            "Update the harness to match it"
        ) from error
    if not model_valid:
        raise UsageError(
            f"{model_label} {model!r} is not valid: use one of "
            f"{', '.join(models)}, or a full model ID such as claude-opus-4-8"
        )
    if effort is not None and effort not in efforts:
        raise UsageError(
            f"{effort_label} {effort!r} is not valid: use one of {', '.join(efforts)}"
        )


STUB_AGENT_MODEL = "haiku"
# A stub needs no tool to answer; naming one keeps it from inheriting every tool.
STUB_AGENT_TOOLS = ("Read",)
STUB_AGENT_REPLY = '{"status": "pass", "issues": [], "summary": "No findings."}'


def build_stub_agents(agent_names: list[str]) -> str:
    """`--agents` JSON defining a stub for every agent, each replying with a fixed clean verdict.

    Each stub names an explicit minimal tool list; an agent definition without
    `tools` inherits every tool of the session.

    A dispatch-graded agent's dispatches then succeed cheaply and the same way
    every trial, so only its choice of agents varies.
    """
    stubs = {
        name: {
            "description": f"Stand-in for the {name} agent.",
            "prompt": (
                "Do not use any tool. Reply with exactly this JSON and nothing else: "
                f"{STUB_AGENT_REPLY}"
            ),
            "model": STUB_AGENT_MODEL,
            "tools": list(STUB_AGENT_TOOLS),
        }
        for name in agent_names
    }
    return json.dumps(stubs, sort_keys=True)


def _load_agent(
    agent: str, agents_dir: Path, grading: AgentGrading
) -> tuple[AgentSpec, ToolProfile]:
    try:
        loaded = load_agent_file(agent, agents_dir)
        profile = resolve_tool_profile(
            agent,
            loaded.frontmatter,
            sandbox=grading.sandbox,
            dispatch=grading.kind is GraderKind.DISPATCH_SET,
        )
        return build_agent_spec(agent, loaded), profile
    except (
        UnknownAgentError,
        WriteCapableAgentError,
        AgentFrontmatterError,
    ) as error:
        hint = AGENT_ERROR_FIX_HINTS.get(type(error), "")
        raise UsageError(f"{error}{hint}") from error


def _relative_to_repo(path: Path) -> str:
    try:
        return path.relative_to(paths.REPO_ROOT).as_posix()
    except ValueError:
        return str(path)
