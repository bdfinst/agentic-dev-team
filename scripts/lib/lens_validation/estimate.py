"""Price a lens-validation sweep before it runs: every dispatch a live run would make.

A lens run dispatches, per arm, the arm's cases times the trials per case. The
baselines run every case and the lens arm only its own, so the estimate counts
what `LensPlan` plans. An arm's cost per dispatch is the size model's estimate
("modelled"). Only an agent whose `cost-metering.jsonl` entries count their
dispatches has a metered per-dispatch cost ("metered"); no entry does today, so
every arm is modelled.

The estimate carries a hash of its content, which includes each arm's dispatches,
per-dispatch cost and cost source. A change to a per-dispatch cost, from the
metering file or the price list, changes the hash, so an approval names exactly
what it approved. The estimate file freezes those per-arm costs.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from model_effort import estimate as size_model
from model_effort.paths import REPO_ROOT

from .labels import BASELINE_AGENT, BASELINE_LABELS
from .metering import Metering
from .planning import LensPlan

ESTIMATES_DIR = REPO_ROOT / "evals" / "lens-validation" / "estimates"
METERED = "metered"
MODELLED = "modelled"
# Dollars are rounded here so the same inputs hash the same on every platform.
USD_DECIMALS = 6
ESTIMATE_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ArmEstimate:
    """One arm's dispatches and what each costs; `source` says where the cost came from."""

    label: str
    dispatches: int
    per_dispatch_usd: float
    source: str

    @property
    def total_usd(self) -> float:
        return _usd(self.dispatches * self.per_dispatch_usd)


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
    def content(self) -> dict:
        """What the hash covers: everything the estimate says, each arm's per-dispatch cost included, and nothing of when it was made."""
        return {
            "schema_version": ESTIMATE_SCHEMA_VERSION,
            "lenses": [
                {
                    "lens": lens.lens,
                    "trials_per_case": lens.trials_per_case,
                    "arms": [
                        {
                            "label": arm.label,
                            "dispatches": arm.dispatches,
                            "per_dispatch_usd": arm.per_dispatch_usd,
                            "cost_source": arm.source,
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
    lens_plan: LensPlan, pricing_table: dict, meters: Metering
) -> LensEstimate:
    """The dispatches of one lens run and their cost, from the arms and cases it plans.

    Raises:
        UsageError: an arm's model has no rate in `pricing_table`.
    """
    plan = lens_plan.plan
    trials = lens_plan.trials.count
    modelled = size_model.estimate_run(
        plan.arms,
        plan.fixtures,
        trials,
        pricing_table,
        arm_fixtures={arm.label: plan.fixtures_for(arm) for arm in plan.arms},
    )
    arms = []
    for arm in plan.arms:
        dispatches = len(plan.fixtures_for(arm)) * trials
        meter = meters.for_agent(_agent_of(arm.label))
        if meter is not None and meter.per_dispatch_usd > 0:
            arms.append(
                ArmEstimate(
                    arm.label, dispatches, _usd(meter.per_dispatch_usd), METERED
                )
            )
        else:
            per_dispatch = modelled.per_trial_usd(arm.label) if dispatches else 0.0
            arms.append(
                ArmEstimate(arm.label, dispatches, _usd(per_dispatch), MODELLED)
            )
    return LensEstimate(lens_plan.lens, trials, tuple(arms))


def write_estimate(estimate: SweepEstimate, directory: Path) -> Path:
    """Write the estimate to `<directory>/<hash>.json` and return that path."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{estimate.hash}.json"
    path.write_text(
        json.dumps(estimate.document(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _agent_of(arm_label: str) -> str:
    """The agent a label's cost is metered under: both baselines run as correctness-review."""
    return BASELINE_AGENT if arm_label in BASELINE_LABELS else arm_label


def _usd(amount: float) -> float:
    return round(amount, USD_DECIMALS)
