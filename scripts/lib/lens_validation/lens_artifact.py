"""Shape the built run artifact into a lens-validation artifact.

The harness builds one artifact per run from the arms that ran. A lens run adds
what its readers need to tell the run apart: the lens, its cases and trial
count, under `lens_validation`. When the lens is `correctness-review` it is
B-correctness, which ran once; the artifact lists it again under the lens's own
label with `same_as` naming the arm that ran, so a reader that looks up the lens
arm finds the trials that count for it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from model_effort.artifact import merge_resumed

from .labels import CORRECTNESS_LABEL

if TYPE_CHECKING:
    from .planning import LensPlan

META_KEY = "lens_validation"
LENS_KEY = "lens"
LENS_CASES_KEY = "lens_cases"
SAME_AS_KEY = "same_as"
# What reading an artifact file raises for a file that is not a readable lens-validation artifact.
UNREADABLE_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


def shape_artifact(
    data: dict, lens_plan: LensPlan, previous_artifact: dict | None = None
) -> dict:
    """The artifact to write for `lens_plan`, from the dict the harness built.

    `previous_artifact` is the artifact a resumed run finishes, without its
    same-arm view; it is joined with `data` first.
    """
    if previous_artifact is not None:
        plan = lens_plan.plan
        data = merge_resumed(
            previous_artifact, data, plan.grading, plan.planned_pairs()
        )
    shaped = {
        **data,
        META_KEY: {
            LENS_KEY: lens_plan.lens,
            "trials_per_case": lens_plan.trials.count,
            "cases": list(lens_plan.cases.stems),
            LENS_CASES_KEY: sorted(lens_plan.cases.own_stems),
            "grading_lenses": {
                case.stem: case.grading_lens for case in lens_plan.cases.entries
            },
            "unconvertible_cases": [
                {"stem": case.stem, "reason": case.reason}
                for case in lens_plan.cases.unconvertible
            ],
        },
    }
    if lens_plan.lens_is_correctness_baseline:
        shaped["arms"] = [*data["arms"], _lens_view(data["arms"], lens_plan)]
    return shaped


def _lens_view(arms: list[dict], lens_plan: LensPlan) -> dict:
    """B-correctness's trials on the lens's own cases, under the lens's label.

    Its totals cover every case B-correctness ran, so the view carries none.
    """
    baseline = next(arm for arm in arms if arm["label"] == CORRECTNESS_LABEL)
    return {
        **baseline,
        "label": lens_plan.lens,
        SAME_AS_KEY: CORRECTNESS_LABEL,
        "estimated_cost_usd": None,
        "estimated_judge_cost_usd": None,
        "totals": None,
        "fixtures": [
            {
                **fixture,
                "trials": [
                    {**trial, "arm": lens_plan.lens} for trial in fixture["trials"]
                ],
            }
            for fixture in baseline["fixtures"]
            if fixture["stem"] in lens_plan.cases.own_stems
        ],
    }
