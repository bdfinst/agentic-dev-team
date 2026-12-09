"""Code-defect mutations: plant one defect in a clean code seed for a review lens.

A seed profile names the lens (`SeedProfile.agent`) and, per mutation, one target
for every site where the defect can be planted. A mutation edits exactly one site.
`_edit.OperatorSwap` enforces that, by refusing any mutant that differs from its
seed in more than one hunk, so the planted defect is the only difference a lens
can be graded on.

Each lens family adds a module here that registers its mutations through
`register_mutation`, builds its targets with `_edit.operator_swap_targets`, and is
imported below. The site finders live in `_sites`.

The module registers mutations only. Real seed profiles for the code family are
registered in Slice 7; until then only tests supply seeds.
"""

from . import (
    comparison,  # noqa: F401  (registers the comparison mutations)
    design,  # noqa: F401
    runtime,  # noqa: F401
    surface,  # noqa: F401
    tests_family,  # noqa: F401
)
