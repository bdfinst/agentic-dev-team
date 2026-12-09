"""Build lens-validation run artifacts, in the shape the harness writes, from per-case outcomes.

`corpus_run` is the one builder tests use: a lens corpus of finding cases `f000...`
and clean cases `c000...`, with the case indexes each arm caught or flagged. Its
output has the keys `read_artifact` and the lens reader require, so a change to
the shape they read fails a test rather than passing on a hand-made dict.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Collection, Mapping, Sequence

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
from lens_validation.labels import (
    CORRECTNESS_LABEL,
    GENERALIST_LABEL,
    is_correctness_baseline,
)
from lens_validation.lens_artifact import (
    CASES_KEY,
    GRADING_LENSES_KEY,
    LENS_CASES_KEY,
    LENS_KEY,
    META_KEY,
    SAME_AS_KEY,
    TRIALS_PER_CASE_KEY,
    UNCONVERTIBLE_KEY,
)
from model_effort.artifact_schema import SCHEMA_VERSION, SUPERSEDED_KEY
from model_effort.grader_config import DEFAULT_GRADING
from model_effort.outcome import Outcome

GENERALIST = GENERALIST_LABEL
CORRECTNESS = CORRECTNESS_LABEL
LENS = "concurrency-review"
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


def totals_block(outcomes_by_case: Mapping[str, Sequence[str]]) -> dict:
    """The arm's totals in the shape the harness writes: outcome counts, then the cost figures."""
    counts = Counter(o for outcomes in outcomes_by_case.values() for o in outcomes)
    return {
        **{outcome.value: counts[outcome.value] for outcome in Outcome},
        "clean_fixture_false_positives": 0,
        "actual_cost_usd": 1.0,
        "unreported_trials_estimate_usd": 0.0,
        "judge_cost_usd": 0.0,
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
    superseded: Collection[tuple[str, int]] = (),
) -> dict:
    """The arm `label`; `superseded` are the `(case, trial number)` pairs a later run replaced."""
    return {
        "label": label,
        "model": "sonnet",
        "model_id": "m-1",
        "model_id_note": None,
        "effort": "high",
        "prompt_source": f"{label}.md",
        "prompt_sha256": hashlib.sha256(label.encode("utf-8")).hexdigest(),
        "estimated_cost_usd": None if same_as else 1.0,
        "estimated_judge_cost_usd": None if same_as else 0.0,
        "session_config": None,
        "tools_enabled": ["Read"],
        "tools_withheld": [],
        "trials_per_fixture": max(map(len, outcomes_by_case.values()), default=0),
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
                        superseded=(case, number) in superseded,
                    )
                    for number, outcome in enumerate(outcomes, start=1)
                ],
            }
            for case, outcomes in outcomes_by_case.items()
        ],
        "totals": None if same_as else totals_block(outcomes_by_case),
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
    own_case_ids: Collection[str] | None = None,
    superseded: Collection[tuple[str, str, int]] = (),
    trials_per_case: int = 3,
) -> dict:
    """An artifact whose arm `label` ran `outcomes[label][case]` (one outcome per trial).

    The cases the lens arm ran are the lens's own, unless `own_case_ids` says
    otherwise. For correctness-review the lens arm is B-correctness's trials on
    those cases, aliased the way the harness writes it. `superseded` are the
    `(arm, case, trial number)` triples a later run replaced.
    """
    severities = severities or {}
    own = sorted(
        own_case_ids
        if own_case_ids is not None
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
            superseded={(c, n) for arm, c, n in superseded if arm == label},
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
                superseded={(c, n) for arm, c, n in superseded if arm == CORRECTNESS},
            )
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "status": status,
        "abort_reason": None if status == "complete" else "interrupt",
        "created": "2026-12-09T10:00:00Z",
        "git_sha": "abc123",
        "agent": lens,
        "grader": DEFAULT_GRADING.kind.value,
        "judge": None,
        "tier_change_eligible": False,
        "fidelity": "read-only-profile",
        "knowledge_dir": "plugins/dev-team/knowledge",
        "session_config": None,
        "arms": arms,
        META_KEY: {
            LENS_KEY: lens,
            TRIALS_PER_CASE_KEY: trials_per_case,
            CASES_KEY: sorted(
                {case for by_case in outcomes.values() for case in by_case}
            ),
            LENS_CASES_KEY: own,
            GRADING_LENSES_KEY: {},
            UNCONVERTIBLE_KEY: [],
        },
    }


def set_trial(raw: dict, arm: str, case: str, number: int, **fields: object) -> None:
    """Replace `fields` on trial `number` (1-based) of `arm` on `case` in the artifact `raw`."""
    [block] = [block for block in raw["arms"] if block["label"] == arm]
    [fixture] = [f for f in block["fixtures"] if f["stem"] == case]
    fixture["trials"][number - 1].update(fields)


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

    Raises:
        ValueError: `caught`, `flagged` or `trials` name correctness-review as an
            arm. Its arm is B-correctness's trials, so name `B-correctness`.
    """
    flagged = flagged or {}
    named = {*caught, *flagged, *(arm for arm, _case in (trials or {}))}
    if is_correctness_baseline(lens) and lens in named:
        raise ValueError(
            f"{lens} is {CORRECTNESS}: name {CORRECTNESS} in caught, flagged and trials"
        )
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
