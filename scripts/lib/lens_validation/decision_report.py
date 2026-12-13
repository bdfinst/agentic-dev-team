"""Write the verdicts as markdown or JSON.

The reports carry no logic of their own: every number comes from the metrics and
every decision and reason from `decide`.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from .decide import DECISIONS
from .labels import BASELINE_AGENT, CORRECTNESS_LABEL, GENERALIST_LABEL
from .metrics import STRONGER_BASELINE_RULE, UngradeableCase
from .planning import DEFAULT_TRIALS
from .stats import MIN_GRADEABLE_TRIALS, MIN_MATCHING_TRIALS
from .verdicts import LensVerdict

NO_DATA = "no data"
NOT_AVAILABLE = "n/a"

_DECISION_NAMES = ", ".join(f"`{name}`" for name in DECISIONS)
# The plan's glossary, in the words the decision log and the ADR use.
GLOSSARY = (
    (
        GENERALIST_LABEL,
        (
            'Baseline arm: generic "review this diff for defects" prompt + shared '
            f"output contract, on {BASELINE_AGENT}'s model/effort"
        ),
    ),
    (
        CORRECTNESS_LABEL,
        f"Baseline arm: `{BASELINE_AGENT}` on its own model/effort",
    ),
    ("Lens arm", "The lens under test"),
    (
        "Caught",
        (
            f"≥{MIN_MATCHING_TRIALS} of {DEFAULT_TRIALS} gradeable trials match "
            "the case's expected finding"
        ),
    ),
    (
        "Caught on a clean case",
        (
            "The arm reported an error or warning on a case that expects none: a "
            "false positive, not a catch"
        ),
    ),
    (
        "Ungradeable",
        (
            f"Fewer than {MIN_GRADEABLE_TRIALS} gradeable trials after harness "
            "errors; never counted as a miss"
        ),
    ),
    (
        "Unique catch",
        (
            "The lens arm caught the case and neither baseline did "
            f"(for {BASELINE_AGENT}: {GENERALIST_LABEL} did not)"
        ),
    ),
    ("Stronger baseline", STRONGER_BASELINE_RULE),
    ("Decisions", f"{_DECISION_NAMES} (exact strings)"),
    (
        "Field evidence",
        (
            "Recorded real reviews, one per line; a review's lenses are the "
            "lens (agent) names that reported a finding in it. A lens's share is "
            "the fraction of reviews that list its name"
        ),
    ),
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
    "Mean cost per trial",
    "Mean wall-clock per trial",
    "Field-evidence share",
    "Harness errors",
    "Artifacts",
)
_PERCENT = "{:.1%}"
_DOLLARS = "${:.2f}"
_SECONDS = "{:.0f} s"


def _summary(report: Sequence[LensVerdict]) -> dict[str, int]:
    return {
        "lenses": len(report),
        **{
            name: sum(1 for v in report if v.decision.kind == name)
            for name in DECISIONS
        },
        "ungradeable": sum(len(v.metrics.ungradeable_cases) for v in report),
    }


def render_json(report: Sequence[LensVerdict]) -> str:
    return json.dumps(
        {
            "lenses": [_lens_dict(verdict) for verdict in report],
            "ungradeable": [
                {
                    "lens": verdict.metrics.lens,
                    "case": case.case_id,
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
                for case in verdict.metrics.ungradeable_cases
            ],
            "summary": _summary(report),
        },
        indent=2,
    )


def _lens_dict(verdict: LensVerdict) -> dict:
    metrics, decision = verdict.metrics, verdict.decision
    return {
        "lens": metrics.lens,
        "decision": decision.kind,
        "reason": decision.reason,
        "next_corpus_size": decision.next_corpus_size,
        "finding_cases": metrics.gradeable_finding_case_count,
        "clean_cases": metrics.clean_case_count,
        "unique_catches": metrics.unique_catches,
        "unique_catch_rate": metrics.unique_rate,
        "interval": list(metrics.unique_rate_interval),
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
        _divider(len(TABLE_HEADER)),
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


def _divider(columns: int) -> str:
    return _row(["---"] * columns)


def _format(value: float | None, template: str) -> str:
    """`value` through `template`, or `n/a` when there is none."""
    return NOT_AVAILABLE if value is None else template.format(value)


def _plural(count: int, noun: str, suffix: str = "s") -> str:
    return f"{count} {noun}{'' if count == 1 else suffix}"


def _cells(verdict: LensVerdict) -> list[str]:
    metrics = verdict.metrics
    low, high = metrics.unique_rate_interval
    return [
        metrics.lens,
        verdict.decision.kind,
        verdict.decision.reason,
        f"{metrics.gradeable_finding_case_count} finding / {metrics.clean_case_count} clean",
        str(metrics.unique_catches),
        _format(metrics.unique_rate, _PERCENT),
        f"{_format(low, _PERCENT)} to {_format(high, _PERCENT)}",
        ", ".join(
            f"{name} {count}"
            for name, count in sorted(metrics.unique_severities.items())
        )
        or "none",
        _format(metrics.lens_false_positive_rate, _PERCENT),
        (
            f"{_format(metrics.baseline_false_positive_rate, _PERCENT)} "
            f"({metrics.stronger_baseline})"
        ),
        _format(metrics.mean_cost_usd, _DOLLARS),
        _format(metrics.mean_wall_clock_s, _SECONDS),
        NO_DATA
        if verdict.field_share is None
        else _format(verdict.field_share, _PERCENT),
        ", ".join(
            f"{arm} {count}" for arm, count in sorted(metrics.harness_errors.items())
        ),
        ", ".join(metrics.run_ids),
    ]


def _ungradeable_section(report: Sequence[LensVerdict]) -> str:
    rows = [
        _row([verdict.metrics.lens, case.case_id, _describe_trials(case)])
        for verdict in report
        for case in verdict.metrics.ungradeable_cases
    ]
    if not rows:
        return "None."
    return "\n".join([_row(["Lens", "Case", "Trials per arm"]), _divider(3), *rows])


def _describe_trials(case: UngradeableCase) -> str:
    return "; ".join(
        f"{arm} {counts.matches} match, {counts.misses} miss, "
        f"{_plural(counts.harness_errors, 'harness error')}"
        for arm, counts in case.trials.items()
    )


def _summary_line(report: Sequence[LensVerdict]) -> str:
    summary = _summary(report)
    counts = ", ".join(f"{summary[name]} {name}" for name in DECISIONS)
    return (
        f"Summary: {_plural(summary['lenses'], 'lens', 'es')}: {counts}; "
        f"{_plural(summary['ungradeable'], 'ungradeable case')}."
    )


def _glossary_rows() -> list[str]:
    return [
        _row(["Term", "Definition"]),
        _divider(2),
        *(_row(row) for row in GLOSSARY),
    ]
