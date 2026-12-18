"""Compare the vet arm against the lens roster on the same cases (#2664 AC 9 and 10).

A lens run made with `--with-vet` holds four arms on the lens's own cases: the
two baselines, the lens, and vet. This module reads those runs and reports:

- Per lens: how many of the lens's finding cases vet and the lens each caught,
  and each one's false-positive rate on the lens's clean cases. A case caught
  means at least 2 of its trials matched, as everywhere in lens validation.
- Pooled over every lens: the roster's catch rate (each case caught by its own
  lens, the lens `/code-review` dispatches for it) against vet's.
- Cost per review: what each architecture spends to review one case's files.
  The roster spends the mean trial cost of every lens dev-team's
  `select_lenses.py` returns for those files. vet spends the mean trial cost of
  its reviewer for each partition that has a card for those files.
- The AC 10 verdict: vet is adopted only when its pooled catch rate is at least
  the roster's and its mean cost per review is lower.

A vet case with no trials is one no vet card applies to: `/vet` dispatches no
reviewer for it, so it counts as not caught on a finding case and as no false
positive on a clean case. A case either arm cannot grade (fewer than 2
gradeable trials) is left out of that lens's comparison and counted.

Cost means use only trials that reported a cost. A lens or partition with no
measured trial is named in `unpriced`, and a review that needs it is left out
of the cost comparison.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from model_effort.artifact_read import TrialRecord
from model_effort.paths import REPO_ROOT

from .lens_run import LensRun
from .metrics import _Case, _pooled_cases
from .stats import CaseOutcome
from .vet_arm import VET_LABEL, VET_SCRIPTS_DIR

FIXTURES_DIR = REPO_ROOT / "evals" / "fixtures"
DEV_TEAM_SCRIPTS_DIR = REPO_ROOT / "plugins" / "dev-team" / "scripts"


@dataclass(frozen=True)
class LensComparison:
    lens: str
    finding_cases: int
    clean_cases: int
    lens_catches: int
    vet_catches: int
    lens_false_positives: int
    vet_false_positives: int
    vet_undispatched: int
    ungradeable: int


@dataclass(frozen=True)
class Comparison:
    lenses: tuple[LensComparison, ...]
    roster_catch_rate: float | None
    vet_catch_rate: float | None
    roster_cost_per_review: float | None
    vet_cost_per_review: float | None
    priced_reviews: int
    unpriced: tuple[str, ...]

    @property
    def adopt_vet(self) -> bool:
        """AC 10: vet catches at least as much as the roster and costs less per review."""
        if None in (
            self.roster_catch_rate,
            self.vet_catch_rate,
            self.roster_cost_per_review,
            self.vet_cost_per_review,
        ):
            return False
        return (
            self.vet_catch_rate >= self.roster_catch_rate
            and self.vet_cost_per_review < self.roster_cost_per_review
        )


def _outcome(case: _Case, arm: str, vet_label: str = VET_LABEL) -> CaseOutcome:
    if arm == vet_label and not case.live(vet_label):
        return CaseOutcome.NOT_CAUGHT
    return case.outcome(arm)


def compare_lens(
    lens: str, cases: Iterable[_Case], vet_label: str = VET_LABEL
) -> LensComparison:
    """Catches and false positives of the lens and the `vet_label` arm on the
    lens's own cases."""
    findings = cleans = lens_catches = vet_catches = 0
    lens_fp = vet_fp = undispatched = ungradeable = 0
    for case in cases:
        lens_out = _outcome(case, lens, vet_label)
        vet_out = _outcome(case, vet_label, vet_label)
        if CaseOutcome.UNGRADEABLE in (lens_out, vet_out):
            ungradeable += 1
            continue
        undispatched += not case.live(vet_label)
        caught = (lens_out is CaseOutcome.CAUGHT, vet_out is CaseOutcome.CAUGHT)
        if case.clean:
            cleans += 1
            lens_fp += caught[0]
            vet_fp += caught[1]
        else:
            findings += 1
            lens_catches += caught[0]
            vet_catches += caught[1]
    return LensComparison(
        lens, findings, cleans, lens_catches, vet_catches, lens_fp, vet_fp,
        undispatched, ungradeable,
    )  # fmt: skip


def _mean_cost(trials: Iterable[TrialRecord]) -> float | None:
    costs = [t.cost_usd for t in trials if t.cost_reported and not t.superseded]
    return sum(costs) / len(costs) if costs else None


def fixture_files(case_id: str, fixtures_dir: Path = FIXTURES_DIR) -> list[str]:
    """The file names a case's fixture holds, as a reviewer would see them changed."""
    directory = fixtures_dir / case_id
    if directory.is_dir():
        return sorted(
            p.relative_to(directory).as_posix()
            for p in directory.rglob("*")
            if p.is_file()
        )
    return sorted(p.name for p in fixtures_dir.glob(f"{case_id}.*") if p.is_file())


def compare(
    runs: Sequence[LensRun],
    roster_lenses: Callable[[list[str]], Sequence[str]],
    vet_partitions: Callable[[list[str]], Sequence[str]],
    partition_of: Mapping[str, str],
    files_of: Callable[[str], list[str]] = fixture_files,
    fallback_cost: Mapping[str, float] | None = None,
    vet_label: str = VET_LABEL,
) -> Comparison:
    """Compare the `vet_label` arm with the roster over `runs`, each a
    `--with-vet` lens run.

    `roster_lenses(files)` names the lenses dev-team dispatches for `files`,
    `vet_partitions(files)` the partition of each vet reviewer dispatched for
    them (a partition appears once per card group under `vet-split`), and
    `partition_of[lens]` the partition of each lens's card. `fallback_cost`
    prices a roster lens these runs did not run, per trial (measured in earlier
    runs, as `trial-costs.json` records).
    """
    by_lens: dict[str, list[LensRun]] = {}
    for run in runs:
        by_lens.setdefault(run.lens, []).append(run)
    cases_by_lens = {lens: _pooled_cases(rs) for lens, rs in sorted(by_lens.items())}
    lenses = tuple(
        compare_lens(lens, cs, vet_label) for lens, cs in cases_by_lens.items()
    )

    all_cases = [c for cs in cases_by_lens.values() for c in cs]
    lens_cost = dict(fallback_cost or {})
    for lens, cs in cases_by_lens.items():
        measured = _mean_cost(t for c in cs for t in c.trials.get(lens, ()))
        if measured is not None:
            lens_cost[lens] = measured
    vet_cost: dict[str, list[TrialRecord]] = {}
    for lens, cs in cases_by_lens.items():
        for case in cs:
            vet_cost.setdefault(partition_of.get(lens, ""), []).extend(
                case.trials.get(vet_label, ())
            )
    partition_cost = {p: _mean_cost(ts) for p, ts in vet_cost.items()}

    roster_costs, vet_costs, unpriced = [], [], set()
    for case in all_cases:
        files = files_of(case.case_id)
        needed = list(roster_lenses(files))
        parts = list(vet_partitions(files))
        missing = [n for n in needed if lens_cost.get(n) is None]
        missing += [f"vet:{p}" for p in parts if partition_cost.get(p) is None]
        if missing or not files:
            unpriced.update(missing)
            continue
        roster_costs.append(sum(lens_cost[n] for n in needed))
        vet_costs.append(sum(partition_cost[p] for p in parts))

    total_findings = sum(lc.finding_cases for lc in lenses)
    return Comparison(
        lenses=lenses,
        roster_catch_rate=_ratio(sum(lc.lens_catches for lc in lenses), total_findings),
        vet_catch_rate=_ratio(sum(lc.vet_catches for lc in lenses), total_findings),
        roster_cost_per_review=_ratio(sum(roster_costs), len(roster_costs)),
        vet_cost_per_review=_ratio(sum(vet_costs), len(vet_costs)),
        priced_reviews=len(roster_costs),
        unpriced=tuple(sorted(unpriced)),
    )


def _ratio(numerator: float, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def selectors(
    group_budget: int | None = None,
) -> tuple[
    Callable[[list[str]], Sequence[str]],
    Callable[[list[str]], Sequence[str]],
    dict[str, str],
]:
    """The real roster selector, vet reviewer selector and card partitions.

    With `group_budget`, the vet selector names a partition once per card
    group, as `/vet --group-budget` dispatches one reviewer per group."""
    for directory in (DEV_TEAM_SCRIPTS_DIR, VET_SCRIPTS_DIR):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    import select_cards
    import select_lenses

    roster, _warnings = select_lenses.build_review_roster(
        select_lenses.DEFAULT_AGENTS_DIR, select_lenses.DEFAULT_REGISTRY
    )
    cards = select_cards.load_cards(select_cards.DEFAULT_CARDS_DIR)

    def roster_lenses(files: list[str]) -> list[str]:
        test_files = select_lenses.test_file_subset(files, root=FIXTURES_DIR)
        return select_lenses.applicable_lenses(files, roster, test_files=test_files)[0]

    def vet_partitions(files: list[str]) -> list[str]:
        selection = select_cards.select(cards, files, None, FIXTURES_DIR)
        if group_budget is None:
            return sorted({c["partition"] for c in selection["cards"]})
        groups = select_cards.selected_groups(cards, selection, group_budget)
        return [p for p, gs in sorted(groups.items()) for _group in gs]

    return roster_lenses, vet_partitions, {c.lens: c.partition for c in cards}
