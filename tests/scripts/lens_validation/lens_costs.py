"""Write the trial-costs file a lens run is priced from."""

from __future__ import annotations

import json
from pathlib import Path

from lens_validation import trial_costs
from lens_world import LENS, LensWorld
from model_effort.paths import AGENTS_DIR

BASELINE_LABELS = ("B-generalist", "B-correctness")


def model_of(label: str) -> str:
    """The model the shipped agent behind `label` runs on; both baselines run on correctness-review's."""
    agent = "correctness-review" if label in BASELINE_LABELS else label
    [line] = [
        line
        for line in (AGENTS_DIR / f"{agent}.md").read_text("utf-8").splitlines()
        if line.startswith("model:")
    ]
    return line.partition(":")[2].strip()


def costs_of(per_trial_usd: dict[str, float]) -> trial_costs.TrialCosts:
    """Each arm label's cost, measured on the model its agent runs on now."""
    return trial_costs.TrialCosts(
        {
            label: trial_costs.MeasuredArm(model_of(label), 4, usd)
            for label, usd in per_trial_usd.items()
        }
    )


def write_trial_costs(path: Path, per_trial_usd: dict[str, float]) -> Path:
    text = trial_costs.render_trial_costs(costs_of(per_trial_usd), [])
    path.write_text(text, encoding="utf-8")
    return path


def edited(path: Path, **changes: object) -> Path:
    """The file at `path` with top-level `changes`."""
    document = {**json.loads(path.read_text(encoding="utf-8")), **changes}
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def measured_world(
    world: LensWorld, baseline_usd: float = 1.0, lens_usd: float | None = None
) -> LensWorld:
    """`world` with a measured cost for each baseline and for its lens (the baselines' unless given)."""
    write_trial_costs(
        world.trial_costs_path,
        {
            **dict.fromkeys(BASELINE_LABELS, baseline_usd),
            LENS: baseline_usd if lens_usd is None else lens_usd,
        },
    )
    return world
