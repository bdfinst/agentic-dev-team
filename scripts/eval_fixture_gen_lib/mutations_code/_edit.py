"""Edits that plant a code defect, and the one-hunk rule every such edit obeys.

`OperatorSwap` is the only place a code mutation changes a seed, and it calls
`require_one_hunk` on every change, so a mutation family built on it cannot skip
the rule. A family declares its swap as data through `operator_swap_targets`.
"""

from __future__ import annotations

import difflib
from collections import Counter
from dataclasses import dataclass

from ..core import MutationError, Target, read_file
from ._sites import COMPARISON_TOKENS, Site, comparison_operator_sites


def replace_site(text: str, site: Site, replacement: str) -> str:
    return text[: site.start] + replacement + text[site.end :]


def require_one_hunk(path: str, seed_text: str, mutant_text: str) -> None:
    """Raise unless the mutant differs from the seed in exactly one contiguous hunk."""
    matcher = difflib.SequenceMatcher(
        None,
        seed_text.splitlines(keepends=True),
        mutant_text.splitlines(keepends=True),
        autojunk=False,
    )
    hunks = sum(1 for tag, *_ in matcher.get_opcodes() if tag != "equal")
    if hunks != 1:
        raise MutationError(
            f"{path}: the mutant differs from the seed in {hunks} hunks, not one"
        )


@dataclass(frozen=True)
class OperatorSwap:
    """Replace the `index`-th (1-based) `ast_type` comparison in `path` with `new`."""

    path: str
    index: int
    ast_type: type
    new: str

    def apply(self, tree: dict[str, str]) -> None:
        seed_text = read_file(tree, self.path)
        token = COMPARISON_TOKENS[self.ast_type]
        sites = comparison_operator_sites(seed_text, self.ast_type)
        if not 1 <= self.index <= len(sites):
            raise MutationError(
                f"{self.path}: swapping `{token}` for `{self.new}` needs `{token}` "
                f"comparison {self.index}, found {len(sites)} site(s)"
            )
        mutant = replace_site(seed_text, sites[self.index - 1], self.new)
        require_one_hunk(self.path, seed_text, mutant)
        tree[self.path] = mutant


def operator_swap_targets(
    path: str,
    source: str,
    ast_type: type,
    new: str,
    *,
    finding_id_prefix: str,
    keywords: tuple[str, ...],
    match: dict | None = None,
) -> tuple[Target, ...]:
    """One target per `ast_type` comparison in the seed's Python file `path`.

    Each target's finding id is `<finding_id_prefix>-<file stem>-line-<line>`;
    when a line holds several sites each id gains `-<n>`, its place on that
    line, so two sites never share an id. A seed with no site gets one blocked target, so the
    generator refuses the mutation and says how many sites it found.
    """
    token = COMPARISON_TOKENS[ast_type]
    sites = comparison_operator_sites(source, ast_type)
    if not sites:
        return (
            Target(
                summary=f"no `{token}` comparison in {path}",
                blocked=f"{path} has no `{token}` comparison site (0 found)",
            ),
        )
    stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    sites_on_line = Counter(site.line for site in sites)
    place_on_line: Counter[int] = Counter()
    ids = []
    for site in sites:
        place_on_line[site.line] += 1
        suffix = f"-{place_on_line[site.line]}" if sites_on_line[site.line] > 1 else ""
        ids.append(f"{finding_id_prefix}-{stem}-line-{site.line}{suffix}")
    return tuple(
        Target(
            summary=f"`{token}` at {path} line {site.line} becomes `{new}`",
            edits=(OperatorSwap(path, index, ast_type, new),),
            finding_id=finding_id,
            keywords=keywords,
            match=dict(match or {}),
        )
        for index, (site, finding_id) in enumerate(
            zip(sites, ids, strict=True), start=1
        )
    )
