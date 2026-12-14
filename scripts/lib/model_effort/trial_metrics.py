"""What one graded trial says about recall, verdict accuracy and noise, apart from each other.

A trial passes only when every check of its expected entry holds, so a `pass`
count mixes three questions: did the agent find each planted defect, did it
give the right verdict, and did it stay under the entry's finding-count caps.
The grader reports each failed check as a message; this module sorts the
messages by the check that produced them, so the verdict can weigh the three
separately. A message it does not recognize counts against recall and verdict
accuracy, as the whole-trial `graded_fail` did before.

A wrong verdict also counts against recall. The `verdict` grader (no finding
IDs) reports a missed finding as a wrong status, and the message alone cannot
tell that grader's miss from the `finding_ids` grader's wrong status; counting
both as a recall miss keeps the first from reading as a catch.

The message prefixes mirror `scripts/eval_graders/finding_ids.py` and
`_common.check_status`; a test grades real answers through that grader and checks
the sorting, so a reworded message fails there.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .outcome import TrialResult

MISSED_FINDING_PREFIX = "expectedFindingIds:"
CAP_PREFIXES = ("maxFindings:", "maxBySeverity.")
# `<field>: expected '<verdict>', got <value>`: the verdict check's message. The
# quote after `expected` keeps range checks (`issueCount: expected 0-3, got 5`) out.
_VERDICT_MESSAGE = re.compile(r"^\w+: expected ['\"].*['\"], (?:got|but) ")


class FailureKind(StrEnum):
    MISSED_FINDING = "missed_finding"
    CAP_VIOLATION = "cap_violation"
    WRONG_VERDICT = "wrong_verdict"
    OTHER = "other"


@dataclass(frozen=True)
class TrialMetrics:
    """One graded trial: every expected finding found and the verdict right, and whether a cap was exceeded."""

    recall_met: bool
    verdict_correct: bool
    cap_violated: bool


def failure_kind(message: str) -> FailureKind:
    """The check a grader failure message came from."""
    if message.startswith(MISSED_FINDING_PREFIX):
        return FailureKind.MISSED_FINDING
    if message.startswith(CAP_PREFIXES):
        return FailureKind.CAP_VIOLATION
    if _VERDICT_MESSAGE.match(message):
        return FailureKind.WRONG_VERDICT
    return FailureKind.OTHER


PASSED = TrialMetrics(recall_met=True, verdict_correct=True, cap_violated=False)


def metrics_for_failure(messages: Sequence[str]) -> TrialMetrics:
    """The metrics of a trial the grader failed, from its failure messages.

    Sort the full messages: `TrialResult.grader_messages` is capped, and a cap that
    cuts a message hides what failed.
    """
    kinds = {failure_kind(message) for message in messages}
    # A failed trial with no recorded reason cannot be shown to have met either.
    unexplained = not kinds or FailureKind.OTHER in kinds
    return TrialMetrics(
        recall_met=not unexplained
        and not kinds & {FailureKind.MISSED_FINDING, FailureKind.WRONG_VERDICT},
        verdict_correct=not unexplained and FailureKind.WRONG_VERDICT not in kinds,
        cap_violated=FailureKind.CAP_VIOLATION in kinds,
    )


def trial_metrics(result: TrialResult) -> TrialMetrics | None:
    """The trial's metrics, or None when it ended without a graded answer.

    A result carries its metrics, computed from the grader's full messages. One
    without (a recorded run read back, a hand-built result) is sorted from its
    recorded, capped messages.
    """
    from .outcome import Outcome

    if result.metrics is not None:
        return result.metrics
    if result.outcome is Outcome.PASS:
        return PASSED
    if result.outcome is Outcome.GRADED_FAIL:
        return metrics_for_failure(result.grader_messages)
    return None
