"""Shape the built run artifact into a lens-validation artifact.

The harness builds one artifact per run from the arms that ran. A lens run adds
what its readers need to tell the run apart: the lens, its cases and trial
count, under `lens_validation`. When the lens is `correctness-review` it is
B-correctness, which ran once; the artifact lists it again under the lens's own
label with `same_as` naming the arm that ran, so a reader that looks up the lens
arm finds the trials that count for it.
"""

from __future__ import annotations

from model_effort.artifact import SUPERSEDED_KEY
from model_effort.eligibility import graded_counts_justify_tier_change
from model_effort.outcome import GRADED_OUTCOMES, Outcome, TrialKind, trial_kind

from .arms import CORRECTNESS_LABEL
from .planning import LensPlan

META_KEY = "lens_validation"
SAME_AS_KEY = "same_as"


def shape_artifact(data: dict, run: LensPlan, previous: dict | None = None) -> dict:
    """The artifact to write for `run`, from the dict the harness built.

    `previous` is the artifact a resumed run finishes, without its same-arm view.
    """
    if previous is not None:
        data = merge_resumed(previous, data)
        data = {**data, "tier_change_eligible": _merged_tier_change_eligible(data, run)}
    shaped = {
        **data,
        META_KEY: {
            "lens": run.lens,
            "trials_per_case": run.trials.count,
            "cases": list(run.cases.stems),
            "lens_cases": sorted(run.cases.lens_stems),
            "grading_lenses": {
                case.stem: case.grading_lens for case in run.cases.cases
            },
            "ungradeable_cases": [
                {"stem": case.stem, "reason": case.reason} for case in run.cases.skipped
            ],
        },
    }
    if run.same_arm:
        shaped["arms"] = [*data["arms"], _lens_view(data["arms"], run)]
    return shaped


def _merged_tier_change_eligible(data: dict, run: LensPlan) -> bool:
    """Whether the graded trials of both sessions meet the floor, on the pairs the plan runs."""
    graded = {
        (arm["label"], fixture["stem"]): sum(
            1
            for trial in fixture["trials"]
            if Outcome(trial["outcome"]) in GRADED_OUTCOMES
        )
        for arm in data["arms"]
        for fixture in arm["fixtures"]
    }
    return graded_counts_justify_tier_change(
        graded, run.plan.planned_pairs(), run.plan.grading
    )


def _lens_view(arms: list[dict], run: LensPlan) -> dict:
    """B-correctness's trials on the lens's own cases, under the lens's label.

    Its totals cover every case B-correctness ran, so the view carries none.
    """
    baseline = next(arm for arm in arms if arm["label"] == CORRECTNESS_LABEL)
    return {
        **baseline,
        "label": run.lens,
        SAME_AS_KEY: CORRECTNESS_LABEL,
        "estimated_cost_usd": None,
        "estimated_judge_cost_usd": None,
        "totals": None,
        "fixtures": [
            {
                **fixture,
                "trials": [{**trial, "arm": run.lens} for trial in fixture["trials"]],
            }
            for fixture in baseline["fixtures"]
            if fixture["stem"] in run.cases.lens_stems
        ],
    }


def merge_resumed(previous: dict, data: dict) -> dict:
    """One artifact holding the trials of an earlier run and of the run that finished it.

    A harness-error trial the later run ran again stays, marked `superseded`,
    beside its replacement. Totals add up everything either run did, superseded
    trials included, since they were paid for, and so do the estimates. The
    original creation time and commit stay.
    """
    later = {arm["label"]: arm for arm in data["arms"]}
    arms = [_merge_arm(arm, later.pop(arm["label"], None)) for arm in previous["arms"]]
    return {
        **data,
        "created": previous["created"],
        "git_sha": previous["git_sha"],
        "arms": [*arms, *later.values()],
    }


def _merge_arm(earlier: dict, later: dict | None) -> dict:
    if later is None:
        return earlier
    later_fixtures = {fixture["stem"]: fixture for fixture in later["fixtures"]}
    fixtures = [
        _merge_fixture(fixture, later_fixtures.pop(fixture["stem"], None))
        for fixture in earlier["fixtures"]
    ]
    model_id, note = _merged_model_id(earlier, later)
    return {
        **later,
        "model_id": model_id,
        "model_id_note": note,
        "session_config": later["session_config"] or earlier["session_config"],
        "estimated_cost_usd": earlier["estimated_cost_usd"]
        + later["estimated_cost_usd"],
        "estimated_judge_cost_usd": earlier["estimated_judge_cost_usd"]
        + later["estimated_judge_cost_usd"],
        "fixtures": [*fixtures, *later_fixtures.values()],
        "totals": _summed(earlier["totals"], later["totals"]),
    }


def _merge_fixture(earlier: dict, later: dict | None) -> dict:
    if later is None:
        return earlier
    rerun = {trial["trial_index"] for trial in later["trials"]}
    kept = [
        {**trial, SUPERSEDED_KEY: True}
        if trial["trial_index"] in rerun and _is_harness_error(trial)
        else trial
        for trial in earlier["trials"]
    ]
    return {
        **later,
        "trials": sorted(
            [*kept, *later["trials"]],
            key=lambda trial: (
                trial["trial_index"],
                not trial.get(SUPERSEDED_KEY, False),
            ),
        ),
    }


def _is_harness_error(trial: dict) -> bool:
    return trial_kind(Outcome(trial["outcome"])) is TrialKind.HARNESS_ERROR


def _merged_model_id(earlier: dict, later: dict) -> tuple[str | None, str | None]:
    reported = sorted(
        {arm["model_id"] for arm in (earlier, later) if arm["model_id"] is not None}
    )
    if len(reported) == 1:
        return reported[0], None
    if reported:
        return None, f"trials reported several model IDs: {', '.join(reported)}"
    return None, later["model_id_note"] or earlier["model_id_note"]


def _summed(earlier: dict, later: dict) -> dict:
    return {key: earlier[key] + later[key] for key in later}
