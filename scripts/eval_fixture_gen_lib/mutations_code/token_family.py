"""Registration of the token-efficiency-review mutation kinds and seeds.

The defect rows, site tables and target builders are in `token_sites`; this
module turns them into registered kinds and seed profiles.
"""

from __future__ import annotations

from ..core import MutationKind, register_mutation, register_seed
from ._targets import WARNING_OR_SUGGESTION, Defect
from .surface import parse_surface_sites
from .token_sites import CLEAN_KINDS, DEFECT_ROWS, TOKEN_SITES, seed_profile

TOKEN_EFFICIENCY = "token-efficiency-review"


def _defect(name, summary, keywords, section, severities=WARNING_OR_SUGGESTION):
    return Defect(name, TOKEN_EFFICIENCY, summary, keywords, severities, section)


def register_token(table: str) -> None:
    defects = {row[0]: _defect(*row) for row in DEFECT_ROWS}
    for name in defects:
        register_mutation(MutationKind(name, "site"))
    for kind in CLEAN_KINDS:
        register_mutation(MutationKind(kind, "derivative", indexed=False))
    for spec in parse_surface_sites(table, "token_family"):
        if (profile := seed_profile(spec, TOKEN_EFFICIENCY, defects)) is not None:
            register_seed(profile)


register_token(TOKEN_SITES)
