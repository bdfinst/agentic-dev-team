"""Plan one lens run: three arms over a cascade of cases, every arm graded by one case's constraints.

The baselines run every case; the lens arm runs its own. When the lens is
`correctness-review` it is B-correctness, so the plan runs that arm once and the
artifact records it under both labels (see `lens_artifact`).
"""

from __future__ import annotations

import dataclasses
import random
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from model_effort.arm import Arm
from model_effort.estimate import require_rates
from model_effort.execution import TrialKey
from model_effort.fixtures import resolve_fixtures
from model_effort.grader_config import DEFAULT_GRADING
from model_effort.paths import REPO_ROOT, EvalPaths, relative_to_repo
from model_effort.plan import (
    RunPlan,
    check_fixture_entries,
    frozen_plan,
    load_agent,
    load_external_scripts,
    refuse_invalid_values,
)
from model_effort.run_id import make_run_id
from model_effort.run_types import RunMetadata
from model_effort.snapshot import InputSnapshot
from model_effort.trial_count import TrialCount

from . import arms as lens_arms
from .cases import LensCases, select_cases, write_graded_entries

RUNS_DIR = REPO_ROOT / "evals" / "lens-validation" / "runs"
DEFAULT_TRIALS = 3
GRADED_DIR_PREFIX = "lens-validation-graded-"


@dataclass(frozen=True)
class LensPlan:
    """The planned run, its cases, and whether the lens arm is B-correctness itself."""

    lens: str
    plan: RunPlan
    cases: LensCases
    trials: TrialCount
    same_arm: bool

    def planned_keys(self) -> frozenset[TrialKey]:
        """Every trial the plan runs, finished or not."""
        return frozenset(
            (arm.label, fixture.stem, number)
            for arm in self.plan.arms
            for fixture in self.plan.fixtures_for(arm)
            for number in range(1, self.trials.count + 1)
        )


@contextmanager
def plan_lens_run(
    lens: str,
    *,
    trials: TrialCount,
    extra_cases: Sequence[str],
    runs_dir: Path,
    now: datetime,
    rng: random.Random,
    git_sha: str | None,
    eval_paths: EvalPaths,
    pricing_table: dict,
    resume: tuple[str, Path] | None = None,
) -> Iterator[LensPlan]:
    """Yield the plan for `lens`, with its artifact path reserved.

    With `resume`, the run ID and artifact path of an existing artifact, nothing
    is reserved: the run finishes that artifact. Leaving the `with` removes the
    run's copy of its inputs and a placeholder still empty.

    Raises:
        UnknownLensError: `lens` is not one the selector can return; nothing else
            is read.
        UsageError: an agent file, a case or a price is unusable, or the artifact
            path is unavailable.
    """
    generalist, correctness, lens_arm = lens_arms.build_arms(lens, eval_paths)
    same_arm = lens == lens_arms.BASELINE_AGENT
    planned_arms = (
        (generalist, correctness) if same_arm else (generalist, correctness, lens_arm)
    )
    load_external_scripts()
    for arm in planned_arms:
        refuse_invalid_values(
            arm.model,
            arm.effort,
            model_label=f"arm {arm.label!r} model",
            effort_label=f"arm {arm.label!r} effort",
        )
    require_rates(planned_arms, None, pricing_table)
    profile = load_agent(lens, eval_paths.agents_dir, DEFAULT_GRADING)[1]
    roster = [name for name, _tag in lens_arms.lens_roster(eval_paths.agents_dir)]
    cases = select_cases(
        lens, roster, eval_paths.expected_dir, eval_paths.fixtures_dir, extra_cases
    )
    with tempfile.TemporaryDirectory(prefix=GRADED_DIR_PREFIX) as graded_dir:
        graded = Path(graded_dir)
        write_graded_entries(lens, cases, graded)
        graded_paths = dataclasses.replace(eval_paths, expected_dir=graded)
        fixtures = resolve_fixtures(
            lens, list(cases.stems), graded, eval_paths.fixtures_dir
        )
        check_fixture_entries(lens, fixtures, graded_paths)
        run_id, artifact_path = resume or (
            make_run_id(now, lens, lens_arm.model, lens_arm.effort, rng),
            None,
        )

        def build(snapshot: InputSnapshot, path: Path) -> RunPlan:
            return RunPlan(
                agent=lens,
                arms=planned_arms,
                profile=profile,
                snapshot=snapshot,
                metadata=RunMetadata(
                    run_id=run_id,
                    created=now,
                    git_sha=git_sha,
                    agent=lens,
                    knowledge_dir=relative_to_repo(eval_paths.knowledge_dir),
                ),
                artifact_path=path,
                grading=DEFAULT_GRADING,
                arm_stems=_arm_stems(planned_arms, cases),
            )

        with frozen_plan(
            graded_paths,
            fixtures,
            runs_dir,
            run_id,
            build,
            artifact_path=artifact_path,
        ) as planned:
            yield LensPlan(lens, planned, cases, trials, same_arm)


def _arm_stems(
    planned_arms: Sequence[Arm], cases: LensCases
) -> dict[str, frozenset[str]]:
    """Every case for a baseline arm, the lens's own for the lens arm."""
    baselines = {lens_arms.GENERALIST_LABEL, lens_arms.CORRECTNESS_LABEL}
    every = frozenset(cases.stems)
    return {
        arm.label: every if arm.label in baselines else cases.lens_stems
        for arm in planned_arms
    }
