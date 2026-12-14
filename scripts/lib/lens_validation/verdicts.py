"""A verdict per lens: its metrics, the decision they lead to and the field share behind it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .decide import AMBIGUOUS, Decision, decide
from .field_evidence import FieldEvidence
from .lens_run import LensRun
from .metrics import LensMetrics, compute_lens_metrics


@dataclass(frozen=True)
class LensVerdict:
    """A lens's metrics, the decision they lead to and the share of field reviews that list its name."""

    metrics: LensMetrics
    decision: Decision
    field_share: float | None


def decide_verdicts(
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
        metrics = compute_lens_metrics(by_lens[lens])
        share = evidence.share(lens) if evidence is not None else None
        result.append(LensVerdict(metrics, decide(metrics, share), share))
    return result


def is_final(report: Sequence[LensVerdict]) -> bool:
    """Whether no lens is ambiguous and no case is ungradeable."""
    return all(
        verdict.decision.kind != AMBIGUOUS and not verdict.metrics.ungradeable_cases
        for verdict in report
    )
