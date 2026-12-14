"""Why a run ended early, and whether it counts as complete.

"Stop" is the operator-facing word for an abort: stop rules, stop notices and
"Stop reasons" in the docs all name an `AbortReason`, the field the artifact records.
"""

from __future__ import annotations

from enum import StrEnum


class AbortReason(StrEnum):
    """Why a run ended before every planned trial ran. Values are the artifact's JSON strings."""

    MAX_COST = "max-cost"
    # A trial was not dispatched because it could pass the approved amount's ceiling.
    SPEND_CEILING = "spend-ceiling"
    INFRA_FAILURE = "infra-failure"
    INTERRUPT = "interrupt"
    HARNESS_ERROR = "harness-error"


class RunStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"

    @classmethod
    def of(cls, abort_reason: AbortReason | None) -> RunStatus:
        """A run is incomplete exactly when something ended it early."""
        return cls.COMPLETE if abort_reason is None else cls.INCOMPLETE
