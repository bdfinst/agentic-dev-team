"""Code-defect mutations: plant one defect in a clean code seed for a review lens.

A seed profile names the lens (`SeedProfile.agent`) and, per mutation, one target
for every site where the defect can be planted. A mutation edits exactly one site
and the generator refuses any mutant that differs from its seed in more than one
hunk, so the planted defect is the only difference a lens can be graded on.

Each lens family adds a module here that registers its mutations through
`register_mutation`, and builds its targets with the site finders in `_sites`.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from ..core import MutationError, MutationKind, Target, register_mutation
from ._sites import (
    comparison_operator_sites,
    replace_site,
    require_one_hunk,
)

LT_TO_LE = "lt-to-le"
register_mutation(MutationKind(LT_TO_LE, "comparison"))

# A reviewer may call a flipped bound an error or only a warning; both count.
LT_TO_LE_KEYWORDS = ("<=", "off-by-one", "boundary", "inclusive", "equal")
LT_TO_LE_SEVERITIES = ["error", "warning"]


@dataclass(frozen=True)
class LtToLe:
    """Replace the `ordinal`-th (1-based) `<` comparison in `path` with `<=`."""

    path: str
    ordinal: int

    def apply(self, tree: dict[str, str]) -> None:
        if self.path not in tree:
            raise MutationError(f"{self.path}: not in the fixture")
        seed_text = tree[self.path]
        sites = comparison_operator_sites(seed_text, "<", ast.Lt)
        if not 1 <= self.ordinal <= len(sites):
            raise MutationError(
                f"{self.path}: {LT_TO_LE} needs `<` comparison {self.ordinal}, "
                f"found {len(sites)} site(s)"
            )
        mutant = replace_site(seed_text, sites[self.ordinal - 1], "<=")
        require_one_hunk(self.path, seed_text, mutant)
        tree[self.path] = mutant


def lt_to_le_targets(path: str, source: str) -> tuple[Target, ...]:
    """One target per `<` comparison in the seed's Python file `path`.

    A seed with no such site gets one blocked target, so the generator refuses
    the mutation and says how many sites it found.
    """
    sites = comparison_operator_sites(source, "<", ast.Lt)
    if not sites:
        return (
            Target(
                summary=f"no `<` comparison in {path}",
                blocked=f"{path} has no `<` comparison site (0 found)",
            ),
        )
    return tuple(
        Target(
            summary=f"`<` at {path} line {site.line} becomes `<=`",
            edits=(LtToLe(path, ordinal),),
            finding_id=f"{LT_TO_LE}-boundary",
            keywords=LT_TO_LE_KEYWORDS,
            match={"severityAnyOf": LT_TO_LE_SEVERITIES},
        )
        for ordinal, site in enumerate(sites, start=1)
    )
