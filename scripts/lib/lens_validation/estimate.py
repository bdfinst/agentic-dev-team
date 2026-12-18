"""Price a lens-validation sweep before it runs: every trial a live run would make.

A lens run runs, per arm, the arm's cases times the trials per case. The
baselines run every case and the lens arm only its own, so the estimate counts
what `LensPlan` plans. An arm's cost per trial is the mean it cost in earlier runs
("measured"), else the highest cost measured on its model ("same model"), else the
size model's estimate ("modelled").

The estimate carries a hash of its content, which includes each arm's trials,
per-trial cost and cost source. A change to a per-trial cost, from the
trial-costs file or the price list, changes the hash, so an approval names exactly
what it approved. The estimate file freezes those per-arm costs. A measured cost
does not depend on the cases, so each arm also carries a digest of what its trials
read: its model, effort and prompt, and the name, task and content of every case.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from model_effort import estimate as size_model
from model_effort.arm import Arm
from model_effort.fixtures import ResolvedFixture
from model_effort.paths import REPO_ROOT

from .planning import LensPlan
from .trial_costs import USD_DECIMALS, TrialCosts

ESTIMATES_DIR = REPO_ROOT / "evals" / "lens-validation" / "estimates"
MEASURED = "measured"
SAME_MODEL = "same model"
MODELLED = "modelled"
ESTIMATE_SCHEMA_VERSION = 2
# What tools leave in a fixture directory; git ignores it, so it is not part of a case.
UNTRACKED_FIXTURE_NAMES = frozenset({"__pycache__", ".DS_Store"})


@dataclass(frozen=True)
class ArmEstimate:
    """One arm's trials and what each costs; `source` says where the cost came from."""

    label: str
    trials: int
    per_trial_usd: float
    source: str
    inputs_sha256: str

    @property
    def total_usd(self) -> float:
        return _usd(self.trials * self.per_trial_usd)


@dataclass(frozen=True)
class LensEstimate:
    lens: str
    trials_per_case: int
    arms: tuple[ArmEstimate, ...]

    @property
    def total_usd(self) -> float:
        return _usd(sum(arm.total_usd for arm in self.arms))


@dataclass(frozen=True)
class SweepEstimate:
    """The estimate of one or more lens runs: per-lens totals, a grand total and a content hash."""

    lenses: tuple[LensEstimate, ...]

    @property
    def grand_total_usd(self) -> float:
        return _usd(sum(lens.total_usd for lens in self.lenses))

    @property
    def per_trial_usd_by_arm(self) -> dict[str, float]:
        """Each arm's estimated cost per trial: the figure the approval, --max-cost and the spend ceiling share.

        A run prices one lens, so each arm label appears once.
        """
        return {
            arm.label: arm.per_trial_usd for lens in self.lenses for arm in lens.arms
        }

    @property
    def content(self) -> dict:
        """What the hash covers: everything the estimate says, each arm's per-trial cost included, and nothing of when it was made."""
        return {
            "schema_version": ESTIMATE_SCHEMA_VERSION,
            "lenses": [
                {
                    "lens": lens.lens,
                    "trials_per_case": lens.trials_per_case,
                    "arms": [
                        {
                            "label": arm.label,
                            "trials": arm.trials,
                            "per_trial_usd": arm.per_trial_usd,
                            "cost_source": arm.source,
                            "inputs_sha256": arm.inputs_sha256,
                            "total_usd": arm.total_usd,
                        }
                        for arm in lens.arms
                    ],
                    "total_usd": lens.total_usd,
                }
                for lens in self.lenses
            ],
            "grand_total_usd": self.grand_total_usd,
        }

    @property
    def hash(self) -> str:
        canonical = json.dumps(self.content, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def document(self) -> dict:
        """The estimate as written to its file: the content and its hash."""
        return {**self.content, "hash": self.hash}


def estimate_lens(
    lens_plan: LensPlan, pricing_table: dict, costs: TrialCosts
) -> LensEstimate:
    """The trials of one lens run and their cost, from the arms and cases it plans.

    Raises:
        UsageError: an arm's model has no rate in `pricing_table`.
    """
    plan = lens_plan.plan
    trials_per_case = lens_plan.trials.count
    modelled = size_model.estimate_run(
        plan.arms,
        plan.fixtures,
        trials_per_case,
        pricing_table,
        arm_fixtures={arm.label: plan.fixtures_for(arm) for arm in plan.arms},
    )
    arms = []
    for arm in plan.arms:
        trials = len(plan.fixtures_for(arm)) * trials_per_case
        if (own := costs.of_arm(arm)) is not None:
            per_trial, source = own, MEASURED
        elif (highest := costs.highest_on_model(arm.model)) is not None:
            per_trial, source = highest, SAME_MODEL
        else:
            per_trial = modelled.per_trial_usd(arm.label) if trials else 0.0
            source = MODELLED
        arms.append(
            ArmEstimate(
                arm.label,
                trials,
                _usd(per_trial),
                source,
                _inputs_sha256(arm, plan.fixtures_for(arm)),
            )
        )
    return LensEstimate(lens_plan.lens, trials_per_case, tuple(arms))


def _inputs_sha256(arm: Arm, fixtures: Iterable[ResolvedFixture]) -> str:
    """A digest of the arm's model, effort and prompt(s) and of each case, whatever order the cases come in.

    The knowledge files an agent may load are not covered.
    """
    cases = {
        fixture.stem: {
            "task": fixture.task,
            "files": {
                name: hashlib.sha256(path.read_bytes()).hexdigest()
                for name, path in _files_of(fixture.path)
            },
        }
        for fixture in fixtures
    }
    inputs = {
        "model": arm.model,
        "effort": arm.effort,
        "prompt": arm.require_prompt().text,
        "cases": cases,
    }
    if arm.case_prompts:
        # Only an arm with per-case prompts adds the key, so every other arm's
        # digest, and the approvals already recorded for it, stay as they were.
        inputs["case_prompts"] = {stem: p.text for stem, p in arm.case_prompts}
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def _files_of(fixture: Path) -> Iterator[tuple[str, Path]]:
    """Each file of a fixture with its path inside it; a single-file fixture is named by its suffix."""
    if not fixture.is_dir():
        yield fixture.suffix, fixture
        return
    for path in fixture.rglob("*"):
        name = path.relative_to(fixture)
        if path.is_file() and UNTRACKED_FIXTURE_NAMES.isdisjoint(name.parts):
            yield name.as_posix(), path


def write_estimate(estimate: SweepEstimate, directory: Path) -> Path:
    """Write the estimate to `<directory>/<hash>.json` and return that path."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{estimate.hash}.json"
    path.write_text(
        json.dumps(estimate.document(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _usd(amount: float) -> float:
    return round(amount, USD_DECIMALS)
