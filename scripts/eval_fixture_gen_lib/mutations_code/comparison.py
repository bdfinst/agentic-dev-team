"""The comparison family: a strict `<` bound that a mutant loosens to `<=`."""

from __future__ import annotations

import ast

from ..core import MutationKind, Target, register_mutation
from ._edit import FINDING_TEXT_FIELDS, operator_swap_targets

LT_TO_LE = "lt-to-le"
register_mutation(MutationKind(LT_TO_LE, "comparison"))

# A reviewer may call a flipped bound an error or only a warning; both count.
_LT_TO_LE_KEYWORDS = (
    "<=",
    "off-by-one",
    "boundary",
    "inclusive",
    "less than or equal",
)
_LT_TO_LE_SEVERITIES = ("error", "warning")


def lt_to_le_targets(path: str, source: str) -> tuple[Target, ...]:
    """One target per `<` comparison in the seed's Python file `path`."""
    return operator_swap_targets(
        path,
        source,
        ast.Lt,
        "<=",
        finding_id_prefix=LT_TO_LE,
        keywords=_LT_TO_LE_KEYWORDS,
        match={
            "severityAnyOf": list(_LT_TO_LE_SEVERITIES),
            "textFields": list(FINDING_TEXT_FIELDS),
        },
    )
