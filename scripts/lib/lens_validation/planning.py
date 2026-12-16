"""Plan one lens run: three arms over a cascade of cases, every arm graded by one case's constraints.

The baselines run every case; the lens arm runs its own. When the lens is
`correctness-review` it is B-correctness, so the plan runs that arm once and the
artifact records it under both labels (see `lens_artifact`).
"""

from __future__ import annotations

import dataclasses
import random
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path

from model_effort.arm import Arm
from model_effort.estimate import require_rates
from model_effort.fixtures import resolve_fixtures
from model_effort.grader_config import DEFAULT_GRADING
from model_effort.paths import REPO_ROOT, EvalPaths
from model_effort.plan import (
    RunPlan,
    check_fixture_entries,
    frozen_plan,
    load_external_scripts,
    refuse_invalid_values,
    run_metadata,
)
from model_effort.run_id import make_run_id
from model_effort.run_types import RunMetadata, TrialKey
from model_effort.snapshot import InputSnapshot
from model_effort.tools import ToolProfile
from model_effort.trial_count import TrialCount

from . import arms as lens_arms
from . import vet_arm
from .cases import LensCases, select_cases, write_graded_entries
from .labels import BASELINE_LABELS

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
    lens_is_correctness_baseline: bool

    def planned_keys(self) -> frozenset[TrialKey]:
        """Every trial the plan runs, finished or not."""
        return frozenset(
            (arm.label, fixture.stem, number)
            for arm in self.plan.arms
            for fixture in self.plan.fixtures_for(arm)
            for number in range(1, self.trials.count + 1)
        )


@dataclass(frozen=True)
class _Preflight:
    """What is checked before anything is copied: the arms the plan runs, the lens's tool profile and its cases."""

    planned_arms: tuple[Arm, ...]
    lens_arm: Arm
    profile: ToolProfile
    cases: LensCases
    lens_is_correctness_baseline: bool
    #: Each vet arm's cases, by arm label.
    vet_case_ids: Mapping[str, frozenset[str]] = dataclasses.field(default_factory=dict)


@contextmanager
def plan_lens_run(
    lens: str,
    *,
    trials: TrialCount,
    extra_case_ids: Sequence[str],
    runs_dir: Path,
    now: datetime,
    rng: random.Random,
    git_sha: str | None,
    eval_paths: EvalPaths,
    pricing_table: dict,
    resume: tuple[str, Path] | None = None,
    with_vet: bool = False,
    vet_group_budget: int | None = None,
    only_case_ids: Sequence[str] | None = None,
) -> Iterator[LensPlan]:
    """Yield the plan for `lens`, with its artifact path reserved.

    With `resume`, the run ID and artifact path of an existing artifact, nothing
    is reserved: the run finishes that artifact. With `with_vet`, the plan adds
    the vet arm (`vet_arm`), which runs the lens's own cases that a vet card
    applies to. `vet_group_budget` also adds the `vet-split` arm, whose
    reviewer carries only the card group that holds the lens's card. Leaving
    the `with` removes the
    run's copy of its inputs and a placeholder still empty.

    Raises:
        UnknownLensError: `lens` is not one the selector can return; nothing else
            is read.
        UsageError: an agent file, a case or a price is unusable, or the artifact
            path is unavailable.
    """
    pre = _preflight(lens, extra_case_ids, eval_paths, pricing_table, only_case_ids)
    with tempfile.TemporaryDirectory(prefix=GRADED_DIR_PREFIX) as graded_dir:
        graded = Path(graded_dir)
        write_graded_entries(lens, pre.cases, graded)
        graded_paths = dataclasses.replace(eval_paths, expected_dir=graded)
        fixtures = resolve_fixtures(
            lens, list(pre.cases.case_ids), graded, eval_paths.fixtures_dir
        )
        check_fixture_entries(lens, fixtures, graded_paths)
        if with_vet:
            pre = _with_vet_arm(lens, pre, fixtures, pricing_table)
            if vet_group_budget is not None:
                pre = _with_vet_arm(
                    lens, pre, fixtures, pricing_table, vet_group_budget
                )
        run_id, artifact_path = resume or (
            make_run_id(now, lens, pre.lens_arm.model, pre.lens_arm.effort, rng),
            None,
        )
        build = partial(
            _build_plan,
            lens=lens,
            pre=pre,
            metadata=run_metadata(lens, run_id, now, git_sha, eval_paths),
        )
        with frozen_plan(
            graded_paths,
            fixtures,
            runs_dir,
            run_id,
            build,
            artifact_path=artifact_path,
        ) as planned:
            yield LensPlan(
                lens, planned, pre.cases, trials, pre.lens_is_correctness_baseline
            )


def _preflight(
    lens: str,
    extra_case_ids: Sequence[str],
    eval_paths: EvalPaths,
    pricing_table: dict,
    only_case_ids: Sequence[str] | None = None,
) -> _Preflight:
    built = lens_arms.build_arms(lens, eval_paths)
    planned_arms = (
        (built.generalist, built.correctness)
        if built.lens_is_correctness_baseline
        else built.arms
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
    cases = select_cases(
        lens,
        built.roster,
        eval_paths.expected_dir,
        eval_paths.fixtures_dir,
        extra_case_ids,
        only_case_ids,
    )
    return _Preflight(
        planned_arms,
        built.lens_arm,
        built.profile,
        cases,
        built.lens_is_correctness_baseline,
    )


def _with_vet_arm(
    lens: str,
    pre: _Preflight,
    fixtures: Sequence,
    pricing_table: dict,
    group_budget: int | None = None,
) -> _Preflight:
    """`pre` with a vet arm added, on the lens's own cases it has a prompt for."""
    own = [f for f in fixtures if f.stem in pre.cases.own_case_ids]
    vet = vet_arm.build_vet_arm(lens, own, group_budget)
    refuse_invalid_values(
        vet.model,
        vet.effort,
        model_label=f"arm {vet.label!r} model",
        effort_label=f"arm {vet.label!r} effort",
    )
    require_rates((vet,), None, pricing_table)
    return dataclasses.replace(
        pre,
        planned_arms=(*pre.planned_arms, vet),
        vet_case_ids={
            **pre.vet_case_ids,
            vet.label: frozenset(stem for stem, _prompt in vet.case_prompts),
        },
    )


def _build_plan(
    snapshot: InputSnapshot,
    artifact_path: Path,
    *,
    lens: str,
    pre: _Preflight,
    metadata: RunMetadata,
) -> RunPlan:
    return RunPlan(
        agent=lens,
        arms=pre.planned_arms,
        profile=pre.profile,
        snapshot=snapshot,
        metadata=metadata,
        artifact_path=artifact_path,
        grading=DEFAULT_GRADING,
        arm_stems=_arm_case_ids(pre.planned_arms, pre.cases, pre.vet_case_ids),
    )


def _arm_case_ids(
    planned_arms: Sequence[Arm],
    cases: LensCases,
    vet_case_ids: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, frozenset[str]]:
    """Every case for a baseline arm, the lens's own for the lens arm, and the
    own cases a vet arm has a prompt for for that vet arm."""
    every = frozenset(cases.case_ids)

    def stems(arm: Arm) -> frozenset[str]:
        if arm.label in BASELINE_LABELS:
            return every
        if arm.label in vet_arm.VET_LABELS:
            return cases.own_case_ids & (vet_case_ids or {}).get(arm.label, frozenset())
        return cases.own_case_ids

    return {arm.label: stems(arm) for arm in planned_arms}
