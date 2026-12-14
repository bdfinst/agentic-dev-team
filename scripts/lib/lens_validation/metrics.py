"""What the runs of one lens say about it: unique catches, false positives, cost and harness errors.

`compute_lens_metrics` applies `stats` to the trials of one lens's runs. Only the cases
every compared arm can grade count; the rest are listed as ungradeable.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from model_effort.artifact_read import TrialRecord
from model_effort.outcome import TrialKind

from .labels import CORRECTNESS_LABEL, GENERALIST_LABEL, is_correctness_baseline
from .lens_run import LensRun
from .stats import CaseOutcome, case_outcome, wilson_interval

UNKNOWN_SEVERITY = "unknown"
# How the stronger baseline is picked; the decision report's glossary quotes it.
STRONGER_BASELINE_RULE = (
    "The baseline arm with more catches on the lens's finding cases; on a "
    "tie, the one with the lower clean-case false-positive rate; if still "
    f"tied, {CORRECTNESS_LABEL}"
)
# The interval of a rate with no finding case to measure it on: it says nothing.
NO_EVIDENCE_INTERVAL = (0.0, 1.0)
# What a clean case's trials say when the arm reported an error or warning: a match is a clean answer.
_FLIPPED = {TrialKind.MATCH: TrialKind.MISS, TrialKind.MISS: TrialKind.MATCH}


class MixedTrialsError(ValueError):
    """Runs of one lens ran different numbers of trials per case, so their cases cannot be pooled."""


@dataclass(frozen=True)
class TrialCounts:
    matches: int
    misses: int
    harness_errors: int


@dataclass(frozen=True)
class UngradeableCase:
    """A case an arm it is compared on has too few gradeable trials for; it decides nothing."""

    case_id: str
    trials: Mapping[str, TrialCounts]


@dataclass(frozen=True)
class LensMetrics:
    """What the runs of one lens say about it, over the cases every compared arm could grade.

    `gradeable_finding_case_count` and `clean_case_count` count those cases;
    `corpus_finding_case_count` counts every finding case the lens has, gradeable
    or not, which is the size of its corpus. `unique_rate_interval` is the 95% Wilson interval of the unique-catch rate.
    The stronger baseline is the one the lens is compared against; its
    false-positive rate is `baseline_false_positive_rate`. `harness_errors`
    counts each arm's harness-error trials on the lens's cases, replaced ones
    left out.
    """

    lens: str
    run_ids: tuple[str, ...]
    gradeable_finding_case_count: int
    clean_case_count: int
    corpus_finding_case_count: int
    unique_catches: int
    unique_rate_interval: tuple[float, float]
    unique_severities: Mapping[str, int]
    lens_false_positive_rate: float | None
    stronger_baseline: str
    baseline_false_positive_rate: float | None
    mean_cost_usd: float | None
    mean_wall_clock_s: float | None
    harness_errors: Mapping[str, int]
    ungradeable_cases: tuple[UngradeableCase, ...]

    @property
    def unique_rate(self) -> float:
        return (
            self.unique_catches / self.gradeable_finding_case_count
            if self.gradeable_finding_case_count
            else 0.0
        )


@dataclass(frozen=True)
class _Case:
    case_id: str
    clean: bool
    trials: Mapping[str, tuple[TrialRecord, ...]]

    def live(self, arm: str) -> tuple[TrialRecord, ...]:
        """The arm's trials that count: a harness error a later run replaced does not."""
        return tuple(t for t in self.trials.get(arm, ()) if not t.superseded)

    def outcome(self, arm: str) -> CaseOutcome:
        """The arm's outcome; on a clean case, caught means it reported an error or warning."""
        kinds = [trial.kind for trial in self.live(arm)]
        if self.clean:
            kinds = [_FLIPPED.get(kind, kind) for kind in kinds]
        return case_outcome(kinds)


# A case with each compared arm's outcome on it.
_Graded = tuple[_Case, Mapping[str, CaseOutcome]]


def compute_lens_metrics(runs: Sequence[LensRun]) -> LensMetrics:
    """The metrics of one lens over its runs.

    A case that several runs cover is read from the last run that has it. A case
    is left out, and listed as ungradeable, when the lens or a baseline it is
    compared against has fewer than 2 gradeable trials on it. correctness-review
    is B-correctness, so it is compared against B-generalist alone.

    Raises:
        ValueError: `runs` is empty or covers more than one lens.
        MixedTrialsError: the runs ran different numbers of trials per case.
    """
    lens = _the_lens(runs)
    _require_one_trial_count(lens, runs)
    cases = _pooled_cases(runs)
    baselines = _baselines(lens)
    findings, cleans, ungradeable_cases = _partition(cases, (lens, *baselines))
    unique = _unique_catches(findings, lens, baselines)
    stronger = _stronger_baseline(findings, cleans, baselines)
    lens_trials = [trial for case in cases for trial in case.trials.get(lens, ())]
    return LensMetrics(
        lens=lens,
        run_ids=tuple(run.run_id for run in runs),
        gradeable_finding_case_count=len(findings),
        clean_case_count=len(cleans),
        corpus_finding_case_count=sum(1 for case in cases if not case.clean),
        unique_catches=len(unique),
        unique_rate_interval=wilson_interval(len(unique), len(findings))
        if findings
        else NO_EVIDENCE_INTERVAL,
        unique_severities=dict(Counter(_severity(case, lens) for case in unique)),
        lens_false_positive_rate=_rate(
            _false_positive_count(cleans, lens), len(cleans)
        ),
        stronger_baseline=stronger,
        baseline_false_positive_rate=_rate(
            _false_positive_count(cleans, stronger), len(cleans)
        ),
        mean_cost_usd=_mean(
            trial.cost_usd for trial in lens_trials if trial.cost_reported
        ),
        mean_wall_clock_s=_mean(trial.wall_clock_s for trial in lens_trials),
        harness_errors=_harness_errors(cases, _view_labels(lens)),
        ungradeable_cases=tuple(ungradeable_cases),
    )


def _unique_catches(
    findings: Iterable[_Graded], lens: str, baselines: Sequence[str]
) -> list[_Case]:
    """The finding cases the lens caught and no compared baseline did."""
    return [
        case
        for case, outcomes in findings
        if outcomes[lens] is CaseOutcome.CAUGHT
        and all(outcomes[arm] is CaseOutcome.NOT_CAUGHT for arm in baselines)
    ]


def _stronger_baseline(
    findings: Sequence[_Graded], cleans: Sequence[_Graded], baselines: Sequence[str]
) -> str:
    """The baseline with more catches; on a tie the one with fewer false positives, then the first."""
    return max(
        baselines,
        key=lambda arm: (
            _catch_count(findings, arm),
            -_false_positive_count(cleans, arm),
        ),
    )


def _partition(
    cases: Iterable[_Case], compared: Sequence[str]
) -> tuple[list[_Graded], list[_Graded], list[UngradeableCase]]:
    """The finding cases, the clean cases and the cases a compared arm cannot grade."""
    findings, cleans, ungradeable_cases = [], [], []
    for case in cases:
        outcomes = {arm: case.outcome(arm) for arm in compared}
        if CaseOutcome.UNGRADEABLE in outcomes.values():
            ungradeable_cases.append(_ungradeable(case, compared))
        else:
            (cleans if case.clean else findings).append((case, outcomes))
    return findings, cleans, ungradeable_cases


def _the_lens(runs: Sequence[LensRun]) -> str:
    lenses = {run.lens for run in runs}
    if len(lenses) != 1:
        raise ValueError(f"need the runs of exactly one lens, got {sorted(lenses)}")
    return lenses.pop()


def _require_one_trial_count(lens: str, runs: Sequence[LensRun]) -> None:
    """A case is caught on 2 matching trials, so cases from runs of unequal trial counts are not comparable."""
    counts = sorted({run.trials_per_case for run in runs})
    if len(counts) > 1:
        raise MixedTrialsError(
            f"the runs of {lens} ran {', '.join(map(str, counts))} trials per case; "
            "pool only runs with the same trials per case, or leave the others out"
        )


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
            if trial.case_id in run.own_case_ids:
                by_case.setdefault(trial.case_id, {}).setdefault(trial.arm, []).append(
                    trial
                )
        for case_id, by_arm in by_case.items():
            cases[case_id] = _Case(
                case_id,
                case_id in run.clean_case_ids,
                {arm: tuple(trials) for arm, trials in by_arm.items()},
            )
    return [cases[case_id] for case_id in sorted(cases)]


def _ungradeable(case: _Case, arms: Iterable[str]) -> UngradeableCase:
    return UngradeableCase(
        case.case_id,
        {arm: _trial_counts(case.live(arm)) for arm in arms},
    )


def _trial_counts(trials: Iterable[TrialRecord]) -> TrialCounts:
    kinds = Counter(trial.kind for trial in trials)
    return TrialCounts(
        kinds[TrialKind.MATCH], kinds[TrialKind.MISS], kinds[TrialKind.HARNESS_ERROR]
    )


def _catch_count(findings: Iterable[_Graded], arm: str) -> int:
    """The finding cases the arm caught: it matched the expected finding."""
    return sum(1 for _case, outcomes in findings if outcomes[arm] is CaseOutcome.CAUGHT)


def _false_positive_count(cleans: Iterable[_Graded], arm: str) -> int:
    """The clean cases the arm reported an error or warning on.

    `_Case.outcome` flips a clean case, so a caught clean case is one the arm
    reported an error or warning on.
    """
    return sum(1 for _case, outcomes in cleans if outcomes[arm] is CaseOutcome.CAUGHT)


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


def _view_labels(lens: str) -> frozenset[str]:
    """The arm labels that only repeat another arm's trials.

    correctness-review's own label is a view of B-correctness's trials.
    """
    return frozenset({lens}) if is_correctness_baseline(lens) else frozenset()


def _harness_errors(cases: Iterable[_Case], views: frozenset[str]) -> dict[str, int]:
    errors: dict[str, int] = {}
    for case in cases:
        for arm in case.trials:
            if arm in views:
                continue
            errors[arm] = errors.get(arm, 0) + sum(
                1 for trial in case.live(arm) if trial.kind is TrialKind.HARNESS_ERROR
            )
    return errors
