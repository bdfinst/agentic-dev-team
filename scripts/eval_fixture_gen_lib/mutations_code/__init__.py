"""Code-defect mutations: plant one defect in a clean code seed for a review lens.

A seed profile names the lens (`SeedProfile.agent`) and, per mutation, one target
for every site where the defect can be planted. An edit that plants a finding
changes exactly one hunk: `_edit.require_one_hunk` refuses any mutant that
differs from its seed in more than one hunk, so the planted defect is the only
difference a lens can be graded on. A behavior-preserving edit (`RenameLocal`,
`RenameIdentifier`, and `splice_site` with `one_hunk=False`) plants nothing and
is exempt: a rename touches every use of a name, and a swap moves two lines past
each other.

Each lens family is a module here that registers its mutations through
`register_mutation` and its seeds through `register_seed`, and is imported below.
`comparison` holds the comparison-operator mutations; `surface`, `design`,
`runtime`, `tests_family`, `a11y_family`, `js_design`, `reactivity`, `smell`,
`provenance_family`, `refactor_family`, `setup_family`, `sql_family` and
`token_family` are the lens families. Most site-table families parse their
tables with `surface`; `sql_family` and `provenance_family` use the parser in
`reactivity`; `setup_family` has its own parser, because a site edits files
beyond the seed's main file. The shared edit helpers live in
`_edit` and the site finders in `_sites`.
"""

from . import (
    a11y_family,  # noqa: F401
    comparison,  # noqa: F401  (registers the comparison mutations)
    design,  # noqa: F401
    js_design,  # noqa: F401
    provenance_family,  # noqa: F401
    reactivity,  # noqa: F401
    refactor_family,  # noqa: F401
    runtime,  # noqa: F401
    setup_family,  # noqa: F401
    smell,  # noqa: F401
    sql_family,  # noqa: F401
    surface,  # noqa: F401
    tests_family,  # noqa: F401
    token_family,  # noqa: F401
)
