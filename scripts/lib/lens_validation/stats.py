"""The statistics a lens decision rests on.

`wilson_interval` bounds a rate from a count; `case_outcome` turns the trials of
one arm on one case into caught, not caught or ungradeable. A harness error is a
trial with no gradeable output, so it says nothing about the arm and is never a
miss. `lens_metrics` applies both to the runs of one lens.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from model_effort.artifact import TrialRecord
from model_effort.outcome import TrialKind

from .arms import CORRECTNESS_LABEL, GENERALIST_LABEL, is_correctness_baseline
from .lens_artifact import LensRun

Z_95 = 1.96
# A lens whose unique-catch rate is provably below this earns no place in a default review.
CUT_THRESHOLD = 0.05
# The most finding cases a lens is validated on; a lens still unclear here runs occasionally.
CORPUS_CAP = 200
# Gradeable trials a case needs before any outcome is decided, and matches that make it caught.
MIN_GRADEABLE_TRIALS = 2
MIN_MATCHING_TRIALS = 2


class CaseOutcome(Enum):
    CAUGHT = "caught"
    NOT_CAUGHT = "not caught"
    UNGRADEABLE = "ungradeable"


def wilson_interval(k: int, n: int) -> tuple[float, float]:
    """The 95% two-sided Wilson score interval for `k` successes in `n` trials.

    Raises:
        ValueError: `n` is not positive or `k` is outside 0 to `n`.
    """
    if n <= 0 or not 0 <= k <= n:
        raise ValueError(f"need 0 <= k <= n and n > 0, got k={k}, n={n}")
    rate = k / n
    z_squared = Z_95**2
    scale = 1 + z_squared / n
    centre = (rate + z_squared / (2 * n)) / scale
    half_width = (
        Z_95 * math.sqrt(rate * (1 - rate) / n + z_squared / (4 * n**2)) / scale
    )
    return max(0.0, centre - half_width), min(1.0, centre + half_width)


def case_outcome(trials: Iterable[TrialKind]) -> CaseOutcome:
    """Caught on at least 2 matching trials; ungradeable below 2 gradeable trials."""
    kinds = list(trials)
    gradeable = sum(1 for kind in kinds if kind is not TrialKind.HARNESS_ERROR)
    if gradeable < MIN_GRADEABLE_TRIALS:
        return CaseOutcome.UNGRADEABLE
    matches = sum(1 for kind in kinds if kind is TrialKind.MATCH)
    return (
        CaseOutcome.CAUGHT if matches >= MIN_MATCHING_TRIALS else CaseOutcome.NOT_CAUGHT
    )


UNKNOWN_SEVERITY = "unknown"
# What a clean case's trials say when the arm reported a finding: a match is a clean answer.
_FLIPPED = {TrialKind.MATCH: TrialKind.MISS, TrialKind.MISS: TrialKind.MATCH}


@dataclass(frozen=True)
class TrialCounts:
    matches: int
    misses: int
    harness_errors: int


@dataclass(frozen=True)
class UngradeableCase:
    """A case an arm it is compared on has too few gradeable trials for; it decides nothing."""

    case: str
    trials: Mapping[str, TrialCounts]


@dataclass(frozen=True)
class LensMetrics:
    """What the runs of one lens say about it, over the cases every compared arm could grade.

    `finding_cases` and `clean_cases` count those cases. `interval` is the 95%
    Wilson interval of the unique-catch rate. The stronger baseline is the one
    the lens is compared against; its false-positive rate is
    `baseline_false_positive_rate`. `harness_errors` counts each arm's
    harness-error trials on the lens's cases, replaced ones left out.
    """

    lens: str
    run_ids: tuple[str, ...]
    finding_cases: int
    clean_cases: int
    unique_catches: int
    interval: tuple[float, float]
    unique_severities: Mapping[str, int]
    lens_false_positive_rate: float | None
    stronger_baseline: str
    baseline_false_positive_rate: float | None
    mean_cost_usd: float | None
    mean_wall_clock_s: float | None
    harness_errors: Mapping[str, int]
    ungradeable: tuple[UngradeableCase, ...]

    @property
    def unique_rate(self) -> float:
        return self.unique_catches / self.finding_cases if self.finding_cases else 0.0


@dataclass(frozen=True)
class _Case:
    stem: str
    clean: bool
    trials: Mapping[str, tuple[TrialRecord, ...]]

    def live(self, arm: str) -> tuple[TrialRecord, ...]:
        """The arm's trials that count: a harness error a later run replaced does not."""
        return tuple(t for t in self.trials.get(arm, ()) if not t.superseded)

    def outcome(self, arm: str) -> CaseOutcome:
        """The arm's outcome; on a clean case, caught means it reported a finding."""
        kinds = [trial.kind for trial in self.live(arm)]
        if self.clean:
            kinds = [_FLIPPED.get(kind, kind) for kind in kinds]
        return case_outcome(kinds)


# A case with each compared arm's outcome on it.
_Graded = tuple[_Case, Mapping[str, CaseOutcome]]


def lens_metrics(runs: Sequence[LensRun]) -> LensMetrics:
    """The metrics of one lens over its runs.

    A case that several runs cover is read from the last run that has it. A case
    is left out, and listed as ungradeable, when the lens or a baseline it is
    compared against has fewer than 2 gradeable trials on it. correctness-review
    is B-correctness, so it is compared against B-generalist alone.

    Raises:
        ValueError: `runs` is empty or covers more than one lens.
    """
    lens = _the_lens(runs)
    cases = _pooled_cases(runs)
    baselines = _baselines(lens)
    compared = (lens, *baselines)
    findings, cleans, ungradeable = _partition(cases, compared)
    unique = [
        case
        for case, outcomes in findings
        if outcomes[lens] is CaseOutcome.CAUGHT
        and all(outcomes[arm] is CaseOutcome.NOT_CAUGHT for arm in baselines)
    ]
    caught = {arm: _count(findings, arm) for arm in baselines}
    flagged = {arm: _count(cleans, arm) for arm in compared}
    stronger = max(baselines, key=lambda arm: (caught[arm], -flagged[arm]))
    lens_trials = [trial for case in cases for trial in case.trials.get(lens, ())]
    return LensMetrics(
        lens=lens,
        run_ids=tuple(run.run_id for run in runs),
        finding_cases=len(findings),
        clean_cases=len(cleans),
        unique_catches=len(unique),
        interval=wilson_interval(len(unique), len(findings))
        if findings
        else (0.0, 1.0),
        unique_severities=dict(Counter(_severity(case, lens) for case in unique)),
        lens_false_positive_rate=_rate(flagged[lens], len(cleans)),
        stronger_baseline=stronger,
        baseline_false_positive_rate=_rate(flagged[stronger], len(cleans)),
        mean_cost_usd=_mean(
            trial.cost_usd for trial in lens_trials if trial.cost_reported
        ),
        mean_wall_clock_s=_mean(trial.wall_clock_s for trial in lens_trials),
        harness_errors=_harness_errors(cases),
        ungradeable=tuple(ungradeable),
    )


def _partition(
    cases: Iterable[_Case], compared: Sequence[str]
) -> tuple[list[_Graded], list[_Graded], list[UngradeableCase]]:
    """The finding cases, the clean cases and the cases a compared arm cannot grade."""
    findings, cleans, ungradeable = [], [], []
    for case in cases:
        outcomes = {arm: case.outcome(arm) for arm in compared}
        if CaseOutcome.UNGRADEABLE in outcomes.values():
            ungradeable.append(_ungradeable(case, compared))
        else:
            (cleans if case.clean else findings).append((case, outcomes))
    return findings, cleans, ungradeable


def _the_lens(runs: Sequence[LensRun]) -> str:
    lenses = {run.lens for run in runs}
    if len(lenses) != 1:
        raise ValueError(f"need the runs of exactly one lens, got {sorted(lenses)}")
    return lenses.pop()


def _baselines(lens: str) -> tuple[str, ...]:
    """The baseline arms the lens is compared against, the one a full tie goes to first."""
    if is_correctness_baseline(lens):
        return (GENERALIST_LABEL,)
    return (CORRECTNESS_LABEL, GENERALIST_LABEL)


def _pooled_cases(runs: Sequence[LensRun]) -> list[_Case]:
    cases: dict[str, _Case] = {}
    for run in runs:
        by_case: dict[str, dict[str, list[TrialRecord]]] = {}
        for trial in run.trials:
            if trial.case_id in run.own_cases:
                by_case.setdefault(trial.case_id, {}).setdefault(trial.arm, []).append(
                    trial
                )
        for stem, by_arm in by_case.items():
            cases[stem] = _Case(
                stem,
                stem in run.clean_cases,
                {arm: tuple(trials) for arm, trials in by_arm.items()},
            )
    return [cases[stem] for stem in sorted(cases)]


def _ungradeable(case: _Case, arms: Iterable[str]) -> UngradeableCase:
    return UngradeableCase(
        case.stem,
        {arm: _trial_counts(case.live(arm)) for arm in arms},
    )


def _trial_counts(trials: Iterable[TrialRecord]) -> TrialCounts:
    kinds = Counter(trial.kind for trial in trials)
    return TrialCounts(
        kinds[TrialKind.MATCH], kinds[TrialKind.MISS], kinds[TrialKind.HARNESS_ERROR]
    )


def _count(cases: Iterable[_Graded], arm: str) -> int:
    return sum(1 for _case, outcomes in cases if outcomes[arm] is CaseOutcome.CAUGHT)


def _severity(case: _Case, lens: str) -> str:
    """The severity the lens's matching trials recorded for the case."""
    for trial in case.live(lens):
        if trial.kind is TrialKind.MATCH and trial.matched_severity is not None:
            return trial.matched_severity
    return UNKNOWN_SEVERITY


def _rate(count: int, total: int) -> float | None:
    return count / total if total else None


def _mean(values: Iterable[float]) -> float | None:
    collected = list(values)
    return sum(collected) / len(collected) if collected else None


def _harness_errors(cases: Iterable[_Case]) -> dict[str, int]:
    errors: dict[str, int] = {}
    for case in cases:
        for arm in case.trials:
            errors[arm] = errors.get(arm, 0) + sum(
                1 for trial in case.live(arm) if trial.kind is TrialKind.HARNESS_ERROR
            )
    return errors
