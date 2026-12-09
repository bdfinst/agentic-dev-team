"""Build lens-validation run artifacts, in the shape the harness writes, from per-case outcomes.

`corpus_run` is the one builder tests use: a lens corpus of finding cases `f000...`
and clean cases `c000...`, with the case indexes each arm caught or flagged. Its
output has the keys `read_artifact` and the lens reader require, so a change to
the shape they read fails a test rather than passing on a hand-made dict.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
from lens_validation.labels import (
    CORRECTNESS_LABEL,
    GENERALIST_LABEL,
    is_correctness_baseline,
)
from lens_validation.lens_artifact import META_KEY, SAME_AS_KEY
from model_effort.artifact import SCHEMA_VERSION, SUPERSEDED_KEY

PASS = "pass"
MISS = "graded_fail"
ERROR = "cli_error"
CAUGHT = (PASS, PASS, PASS)
MISSED = (MISS, MISS, MISS)
TRIAL_COST_USD = 0.30
TRIAL_WALL_CLOCK_S = 40.0


def finding_case(index: int) -> str:
    return f"f{index:03d}"


def clean_case(index: int) -> str:
    return f"c{index:03d}"


def trial(
    arm: str,
    case: str,
    index: int,
    outcome: str,
    *,
    severity: str | None = None,
    superseded: bool = False,
    cost: float = TRIAL_COST_USD,
    wall_clock_s: float = TRIAL_WALL_CLOCK_S,
) -> dict:
    return {
        "arm": arm,
        "case_id": case,
        "trial_index": index,
        "outcome": outcome,
        "cost_usd": cost,
        "cost_reported": True,
        "grader_messages": [],
        "error": "boom" if outcome == ERROR else None,
        "judge_cost_usd": None,
        "metrics": None,
        "wall_clock_s": wall_clock_s,
        "matched_severity": severity,
        **({SUPERSEDED_KEY: True} if superseded else {}),
    }


def arm_block(
    label: str,
    outcomes_by_case: Mapping[str, Sequence[str]],
    clean: Collection[str],
    severities: Mapping[str, str],
    *,
    cost: float = TRIAL_COST_USD,
    wall_clock_s: float = TRIAL_WALL_CLOCK_S,
    same_as: str | None = None,
) -> dict:
    return {
        "label": label,
        "model": "sonnet",
        "model_id": "m-1",
        "model_id_note": None,
        "effort": "high",
        "prompt_source": f"{label}.md",
        "estimated_cost_usd": None if same_as else 1.0,
        "estimated_judge_cost_usd": None if same_as else 0.0,
        "session_config": None,
        "fixtures": [
            {
                "stem": case,
                "kind": "file",
                "expected_clean": case in clean,
                "trials": [
                    trial(
                        label,
                        case,
                        number,
                        outcome,
                        severity=severities.get(case) if outcome == PASS else None,
                        cost=cost,
                        wall_clock_s=wall_clock_s,
                    )
                    for number, outcome in enumerate(outcomes, start=1)
                ],
            }
            for case, outcomes in outcomes_by_case.items()
        ],
        "totals": None
        if same_as
        else {"actual_cost_usd": 1.0, "unreported_trials_estimate_usd": 0.0},
        **({SAME_AS_KEY: same_as} if same_as else {}),
    }


def run_artifact(
    lens: str,
    outcomes: Mapping[str, Mapping[str, Sequence[str]]],
    *,
    clean: Collection[str] = (),
    severities: Mapping[str, str] | None = None,
    run_id: str = "run-1",
    status: str = "complete",
    cost: float = TRIAL_COST_USD,
    wall_clock_s: float = TRIAL_WALL_CLOCK_S,
    own_cases: Collection[str] | None = None,
) -> dict:
    """An artifact whose arm `label` ran `outcomes[label][case]` (one outcome per trial).

    The cases the lens arm ran are the lens's own, unless `own_cases` says
    otherwise. For correctness-review the lens arm is B-correctness's trials on
    those cases, aliased the way the harness writes it.
    """
    severities = severities or {}
    own = sorted(
        own_cases
        if own_cases is not None
        else outcomes.get(lens, outcomes[CORRECTNESS_LABEL])
    )
    arms = [
        arm_block(
            label,
            by_case,
            clean,
            severities,
            cost=cost,
            wall_clock_s=wall_clock_s,
        )
        for label, by_case in outcomes.items()
        if not (is_correctness_baseline(lens) and label == lens)
    ]
    if is_correctness_baseline(lens):
        arms.append(
            arm_block(
                lens,
                {case: outcomes[CORRECTNESS_LABEL][case] for case in own},
                clean,
                severities,
                cost=cost,
                wall_clock_s=wall_clock_s,
                same_as=CORRECTNESS_LABEL,
            )
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "status": status,
        "created": "2026-12-09T10:00:00Z",
        "git_sha": "abc123",
        "arms": arms,
        META_KEY: {
            "lens": lens,
            "trials_per_case": 3,
            "cases": sorted(
                {case for by_case in outcomes.values() for case in by_case}
            ),
            "lens_cases": own,
            "grading_lenses": {},
            "unconvertible_cases": [],
        },
    }


def corpus_run(
    lens: str,
    caught: Mapping[str, Collection[int]],
    *,
    findings: int = 80,
    clean: int = 20,
    flagged: Mapping[str, Collection[int]] | None = None,
    trials: Mapping[tuple[str, str], Sequence[str]] | None = None,
    **options,
) -> dict:
    """A run over `findings` finding cases and `clean` clean cases.

    `caught[arm]` are the finding-case indexes the arm caught on every trial and
    `flagged[arm]` the clean-case indexes it reported a finding on. An arm in
    neither mapping misses every finding and flags nothing; the lens and both
    baselines always run. `trials[(arm, case)]` replaces that arm's outcomes on one case.
    """
    flagged = flagged or {}
    clean_cases = {clean_case(index) for index in range(clean)}
    arm_labels = (
        {GENERALIST_LABEL, CORRECTNESS_LABEL, lens} | set(caught) | set(flagged)
    )
    outcomes = {
        label: {
            **{
                finding_case(index): CAUGHT
                if index in caught.get(label, ())
                else MISSED
                for index in range(findings)
            },
            **{
                clean_case(index): MISSED if index in flagged.get(label, ()) else CAUGHT
                for index in range(clean)
            },
        }
        for label in sorted(arm_labels)
    }
    for (label, case), replaced in (trials or {}).items():
        outcomes[label][case] = replaced
    return run_artifact(lens, outcomes, clean=clean_cases, **options)
