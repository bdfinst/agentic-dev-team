"""Join the artifact of an earlier run with the one that finished it; pure."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from .artifact import pick_model_id
from .artifact_schema import GRADED_KINDS, SUPERSEDED_KEY
from .eligibility import graded_counts_justify_tier_change
from .grader_config import AgentGrading
from .outcome import Outcome, TrialKind, trial_kind


def merge_resumed(
    previous: dict,
    data: dict,
    grading: AgentGrading,
    planned_pairs: Collection[tuple[str, str]],
) -> dict:
    """One artifact holding the trials of an earlier run and of the run that finished it.

    A harness-error trial the later run ran again stays, marked `superseded`,
    beside its replacement. Totals add up everything either run did, superseded
    trials included, since they were paid for, and so do the estimates. The
    original creation time and commit stay. `tier_change_eligible` is worked out
    again from the graded trials of both runs over `planned_pairs`.
    """
    later = {arm["label"]: arm for arm in data["arms"]}
    arms = [_merge_arm(arm, later.pop(arm["label"], None)) for arm in previous["arms"]]
    arms = [*arms, *later.values()]
    return {
        **data,
        "created": previous["created"],
        "git_sha": previous["git_sha"],
        "tier_change_eligible": _merged_tier_change_eligible(
            arms, grading, planned_pairs
        ),
        "arms": arms,
    }


def _merged_tier_change_eligible(
    arms: Sequence[dict],
    grading: AgentGrading,
    planned_pairs: Collection[tuple[str, str]],
) -> bool:
    graded = {
        (arm["label"], fixture["stem"]): sum(
            1 for trial in fixture["trials"] if _kind(trial) in GRADED_KINDS
        )
        for arm in arms
        for fixture in arm["fixtures"]
    }
    return graded_counts_justify_tier_change(graded, planned_pairs, grading)


def _kind(trial: Mapping) -> TrialKind:
    return trial_kind(Outcome(trial["outcome"]))


def _merge_arm(earlier: dict, later: dict | None) -> dict:
    if later is None:
        return earlier
    later_fixtures = {fixture["stem"]: fixture for fixture in later["fixtures"]}
    fixtures = [
        _merge_fixture(fixture, later_fixtures.pop(fixture["stem"], None))
        for fixture in earlier["fixtures"]
    ]
    model_id, note = pick_model_id(
        [earlier["model_id"], later["model_id"]],
        [later["model_id_note"], earlier["model_id_note"]],
    )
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
        if trial["trial_index"] in rerun and _kind(trial) is TrialKind.HARNESS_ERROR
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


def _summed(earlier: dict, later: dict) -> dict:
    return {key: earlier[key] + later[key] for key in later}
