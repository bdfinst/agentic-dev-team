"""Code-defect mutations: plant one defect in a clean code seed for a review lens.

A seed profile names the lens (`SeedProfile.agent`) and, per mutation, one target
for every site where the defect can be planted. A mutation edits exactly one site:
`_edit.require_one_hunk` refuses any mutant that differs from its seed in more
than one hunk, so the planted defect is the only difference a lens can be graded
on.

Each lens family is a module here that registers its mutations through
`register_mutation` and its seeds through `register_seed`, and is imported below.
`comparison` holds the comparison-operator mutations, `surface`, `design`,
`runtime` and `tests_family` the lens families. The shared edit helpers live in
`_edit` and the site finders in `_sites`.
"""

from . import (
    comparison,  # noqa: F401  (registers the comparison mutations)
    design,  # noqa: F401
    runtime,  # noqa: F401
    surface,  # noqa: F401
    tests_family,  # noqa: F401
)
