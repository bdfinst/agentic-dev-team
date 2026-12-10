"""The comparison family: a bound that a mutant moves by one (`<` to `<=`, `>` to `>=`, ...)."""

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


GT_TO_GE = "gt-to-ge"
GE_TO_GT = "ge-to-gt"
LE_TO_LT = "le-to-lt"
for _name in (GT_TO_GE, GE_TO_GT, LE_TO_LT):
    register_mutation(MutationKind(_name, "comparison"))

_BOUNDARY_COMMON = ("off-by-one", "boundary")
# kind -> (operator it replaces, replacement, keywords a correct report contains)
_BOUNDARY_SWAPS = {
    GT_TO_GE: (
        ast.Gt,
        ">=",
        (">=", *_BOUNDARY_COMMON, "inclusive", "greater than or equal"),
    ),
    GE_TO_GT: (
        ast.GtE,
        ">",
        ("`>`", "'>'", *_BOUNDARY_COMMON, "exclusive", "strict", "greater than"),
    ),
    LE_TO_LT: (
        ast.LtE,
        "<",
        ("`<`", "'<'", *_BOUNDARY_COMMON, "exclusive", "strict", "less than"),
    ),
}


def boundary_targets(path: str, source: str) -> dict[str, tuple[Target, ...]]:
    """For each boundary kind, one target per comparison it can move in `path`."""
    return {
        name: operator_swap_targets(
            path,
            source,
            ast_type,
            new,
            finding_id_prefix=name,
            keywords=keywords,
            match={
                "severityAnyOf": list(_LT_TO_LE_SEVERITIES),
                "textFields": list(FINDING_TEXT_FIELDS),
            },
        )
        for name, (ast_type, new, keywords) in _BOUNDARY_SWAPS.items()
    }
