"""Decide each lens from its runs and write the decisions as markdown or JSON.

A verdict is a lens's metrics, the decision they lead to and the share of field
reviews that list its category. The reports carry no logic of their own: every
number comes from the metrics and every decision and reason from `decide`.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from .decide import (
    AMBIGUOUS,
    CUT,
    KEEP,
    RUN_OCCASIONALLY,
    Decision,
    FieldEvidence,
    decide,
)
from .lens_artifact import LensRun
from .stats import LensMetrics, UngradeableCase, lens_metrics

DECISIONS = (KEEP, CUT, RUN_OCCASIONALLY, AMBIGUOUS)
NO_DATA = "no data"
NOT_AVAILABLE = "n/a"

# The plan's glossary, in the words the decision log and the ADR use.
GLOSSARY = (
    (
        "B-generalist",
        (
            'Baseline arm: generic "review this diff for defects" prompt + shared '
            "output contract, on correctness-review's model/effort"
        ),
    ),
    (
        "B-correctness",
        "Baseline arm: `correctness-review` on its own model/effort",
    ),
    ("Lens arm", "The lens under test"),
    ("Caught", "≥2 of 3 gradeable trials match the case's expected finding"),
    (
        "Ungradeable",
        "Fewer than 2 gradeable trials after harness errors; never counted as a miss",
    ),
    (
        "Unique catch",
        (
            "The lens arm caught the case and neither baseline did "
            "(for correctness-review: B-generalist did not)"
        ),
    ),
    (
        "Stronger baseline",
        (
            "The baseline arm with more catches on the lens's finding cases; on a "
            "tie, the one with the lower clean-case false-positive rate; if still "
            "tied, B-correctness"
        ),
    ),
    ("Decisions", "`keep`, `cut`, `run-occasionally`, `ambiguous` (exact strings)"),
)
TABLE_HEADER = (
    "Lens",
    "Decision",
    "Reason",
    "Corpus",
    "Unique catches",
    "Unique catch rate",
    "95% interval",
    "Unique catch severities",
    "False-positive rate",
    "Stronger baseline false-positive rate",
    "Mean cost per dispatch",
    "Mean wall-clock per dispatch",
    "Field-evidence share",
    "Harness errors",
    "Artifacts",
)


@dataclass(frozen=True)
class LensVerdict:
    metrics: LensMetrics
    decision: Decision
    field_share: float | None


def verdicts(
    runs: Sequence[LensRun], evidence: FieldEvidence | None
) -> list[LensVerdict]:
    """One verdict per lens the runs cover, in lens order.

    `field_share` is `None` ("no data") without field evidence.
    """
    by_lens: dict[str, list[LensRun]] = {}
    for run in runs:
        by_lens.setdefault(run.lens, []).append(run)
    result = []
    for lens in sorted(by_lens):
        metrics = lens_metrics(by_lens[lens])
        share = evidence.share(lens) if evidence else None
        result.append(LensVerdict(metrics, decide(metrics, share), share))
    return result


def all_decided(report: Sequence[LensVerdict]) -> bool:
    """Whether no lens is ambiguous and no case is ungradeable."""
    return all(
        verdict.decision.decision != AMBIGUOUS and not verdict.metrics.ungradeable
        for verdict in report
    )


def _summary(report: Sequence[LensVerdict]) -> dict[str, int]:
    return {
        "lenses": len(report),
        **{
            name: sum(1 for v in report if v.decision.decision == name)
            for name in DECISIONS
        },
        "ungradeable": sum(len(v.metrics.ungradeable) for v in report),
    }


def render_json(report: Sequence[LensVerdict]) -> str:
    return json.dumps(
        {
            "lenses": [_lens_dict(verdict) for verdict in report],
            "ungradeable": [
                {
                    "lens": verdict.metrics.lens,
                    "case": case.case,
                    "trials": {
                        arm: {
                            "matches": counts.matches,
                            "misses": counts.misses,
                            "harness_errors": counts.harness_errors,
                        }
                        for arm, counts in case.trials.items()
                    },
                }
                for verdict in report
                for case in verdict.metrics.ungradeable
            ],
            "summary": _summary(report),
        },
        indent=2,
    )


def _lens_dict(verdict: LensVerdict) -> dict:
    metrics, decision = verdict.metrics, verdict.decision
    return {
        "lens": metrics.lens,
        "decision": decision.decision,
        "reason": decision.reason,
        "next_corpus_size": decision.next_corpus_size,
        "finding_cases": metrics.finding_cases,
        "clean_cases": metrics.clean_cases,
        "unique_catches": metrics.unique_catches,
        "unique_catch_rate": metrics.unique_rate,
        "interval": list(metrics.interval),
        "unique_catch_severities": dict(metrics.unique_severities),
        "false_positive_rate": metrics.lens_false_positive_rate,
        "stronger_baseline": metrics.stronger_baseline,
        "baseline_false_positive_rate": metrics.baseline_false_positive_rate,
        "mean_cost_usd": metrics.mean_cost_usd,
        "mean_wall_clock_s": metrics.mean_wall_clock_s,
        "field_evidence_share": verdict.field_share,
        "harness_errors": dict(metrics.harness_errors),
        "artifacts": list(metrics.run_ids),
    }


def render_markdown(report: Sequence[LensVerdict]) -> str:
    """The metrics table, the ungradeable cases, a summary line and the glossary."""
    rows = [
        _row(TABLE_HEADER),
        _row(["---"] * len(TABLE_HEADER)),
        *(_row(_cells(verdict)) for verdict in report),
    ]
    sections = [
        "# Lens roster decisions",
        "## Metrics\n\n" + "\n".join(rows),
        "## Ungradeable cases\n\n" + _ungradeable_section(report),
        _summary_line(report),
        "## Glossary\n\n" + "\n".join(_glossary_rows()),
    ]
    return "\n\n".join(sections) + "\n"


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _cells(verdict: LensVerdict) -> list[str]:
    metrics = verdict.metrics
    return [
        metrics.lens,
        verdict.decision.decision,
        verdict.decision.reason,
        f"{metrics.finding_cases} finding / {metrics.clean_cases} clean",
        str(metrics.unique_catches),
        _percent(metrics.unique_rate),
        f"{_percent(metrics.interval[0])} to {_percent(metrics.interval[1])}",
        ", ".join(
            f"{name} {count}"
            for name, count in sorted(metrics.unique_severities.items())
        )
        or "none",
        _percent(metrics.lens_false_positive_rate),
        f"{_percent(metrics.baseline_false_positive_rate)} ({metrics.stronger_baseline})",
        NOT_AVAILABLE
        if metrics.mean_cost_usd is None
        else f"${metrics.mean_cost_usd:.2f}",
        NOT_AVAILABLE
        if metrics.mean_wall_clock_s is None
        else f"{metrics.mean_wall_clock_s:.0f} s",
        NO_DATA if verdict.field_share is None else _percent(verdict.field_share),
        ", ".join(
            f"{arm} {count}" for arm, count in sorted(metrics.harness_errors.items())
        ),
        ", ".join(metrics.run_ids),
    ]


def _percent(value: float | None) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.1%}"


def _ungradeable_section(report: Sequence[LensVerdict]) -> str:
    rows = [
        _row([verdict.metrics.lens, case.case, _trial_counts(case)])
        for verdict in report
        for case in verdict.metrics.ungradeable
    ]
    if not rows:
        return "None."
    return "\n".join(
        [_row(["Lens", "Case", "Trials per arm"]), _row(["---"] * 3), *rows]
    )


def _trial_counts(case: UngradeableCase) -> str:
    return "; ".join(
        f"{arm} {counts.matches} match, {counts.misses} miss, "
        f"{counts.harness_errors} harness error{'' if counts.harness_errors == 1 else 's'}"
        for arm, counts in case.trials.items()
    )


def _summary_line(report: Sequence[LensVerdict]) -> str:
    summary = _summary(report)
    lenses = summary["lenses"]
    ungradeable = summary["ungradeable"]
    counts = ", ".join(f"{summary[name]} {name}" for name in DECISIONS)
    return (
        f"Summary: {lenses} lens{'' if lenses == 1 else 'es'}: {counts}; "
        f"{ungradeable} ungradeable case{'' if ungradeable == 1 else 's'}."
    )


def _glossary_rows() -> list[str]:
    return [
        _row(["Term", "Definition"]),
        _row(["---", "---"]),
        *(_row(row) for row in GLOSSARY),
    ]
