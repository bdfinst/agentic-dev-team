"""Shared helpers for the code-defect families: target ids, targets, edits and the one-hunk rule.

`finding_ids`, `no_site_target` and `make_target` build the targets of every
family, so they number their ids, refuse a kind with no site and label a planted
defect alike. `require_one_hunk` is the one place the one-hunk rule lives: an
edit that plants a finding must change one hunk, and `splice_site` (the edit of
a found site), `ExactReplace` (the edit of a known text) and `OperatorSwap`
call it, so a family cannot skip it. A behavior-preserving edit (`RenameLocal`,
`core.RenameIdentifier` and `splice_site` with `one_hunk=False`) plants nothing
and is exempt: a rename touches every use of a name. `mutant_hazard` finds a
mutant that would crash instead of showing its labelled defect, and
`FINDING_TEXT_FIELDS` names the finding fields a label's keywords search.
"""

from __future__ import annotations

import ast
import difflib
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath

from eval_graders._common import mentions

from ..core import MutationError, Near, Target, read_file
from ._sites import (
    COMPARISON_TOKENS,
    Site,
    SourceIndex,
    comparison_operator_sites,
    fstring_interior,
    names_around,
    parse_or_none,
    undefined_names,
)

# A finding's `file` field echoes the staged fixture name, which holds the
# mutation name, and its `category` and `criterion` echo the lens's rule ids and
# the spec; a keyword is looked for in these two fields only.
FINDING_TEXT_FIELDS = ["message", "suggestedFix"]

# A name shorter than this is too common a word to say which site a report means.
MIN_ANCHOR_LENGTH = 4


def anchor_names(*candidates: str) -> tuple[str, ...]:
    """The candidates a report can quote to name a site, each once, long ones only."""
    return tuple(
        dict.fromkeys(name for name in candidates if len(name) >= MIN_ANCHOR_LENGTH)
    )


FIXTURES_DIR = Path(__file__).resolve().parents[3] / "evals" / "fixtures"


def require_fixtures_dir() -> Path:
    """The fixtures directory; a missing one is an error, not an empty corpus.

    A seed whose own directory is absent is skipped by its family, which is only
    safe while the directory that holds every seed is there.
    """
    if not FIXTURES_DIR.is_dir():
        raise MutationError(f"the fixtures directory {FIXTURES_DIR} does not exist")
    return FIXTURES_DIR


def replace_site(text: str, site: Site, replacement: str) -> str:
    return text[: site.start] + replacement + text[site.end :]


def finding_ids(
    kind: str, path: str | Sequence[str], lines: Sequence[int]
) -> list[str]:
    """`<kind>-<file stem>-line-<line>` for each of `lines`, in order.

    `path` is the one file all the lines are in, or one file per line. An id that
    two sites would share gains `-<n>`, the site's place among those that share
    it, so no two sites share an id and a lone site keeps its plain one.
    """
    paths = [path] * len(lines) if isinstance(path, str) else list(path)
    bases = [
        f"{kind}-{PurePosixPath(place).stem}-line-{line}"
        for place, line in zip(paths, lines, strict=True)
    ]
    shared = Counter(bases)
    seen: Counter[str] = Counter()
    ids = []
    for base in bases:
        seen[base] += 1
        ids.append(f"{base}-{seen[base]}" if shared[base] > 1 else base)
    return ids


def make_target(
    summary: str,
    edits: tuple = (),
    *,
    blocked: str | None = None,
    finding_id: str | None = None,
    keywords: tuple[str, ...] = (),
    severities: Sequence[str] = (),
    text_fields: Sequence[str] = FINDING_TEXT_FIELDS,
    fields: Sequence[str] = (),
    provenance: str = "",
    names: Sequence[str] = (),
    exact_names: Sequence[str] = (),
    places: Sequence[tuple[str, int]] = (),
) -> Target:
    """One target: refused (`blocked`), a clean derivative, or a planted defect.

    A blocked target keeps only its reason, and a clean one (no `finding_id`)
    only its edits. The label (the keywords, the match on severity and text
    fields, the contract provenance) is set only when a defect is planted, so no
    family can leave a label on a case that expects no finding. `keywords` say
    what kind of defect a report names; `names` and `places` say where, and the
    generator adds the lines the edit changes to the places. A name that holds a
    keyword is dropped, because a report that only quotes it would then match;
    an `exact_names` entry, such as a criterion number, is kept as given.
    """
    if blocked:
        return Target(summary, blocked=blocked)
    if finding_id is None:
        return Target(summary, edits=edits)
    match = {"fields": list(fields)} if fields else {}
    match["severityAnyOf"] = list(severities)
    match["textFields"] = list(text_fields)
    return Target(
        summary,
        edits=edits,
        finding_id=finding_id,
        keywords=keywords,
        match=match,
        near=Near(
            tuple(
                dict.fromkeys(
                    [
                        *(n for n in names if not _says_the_kind(n, keywords)),
                        *exact_names,
                    ]
                )
            ),
            tuple(places),
        ),
        provenance=provenance,
    )


def _says_the_kind(name: str, keywords: Sequence[str]) -> bool:
    return any(mentions(name, keyword) for keyword in keywords)


def no_site_target(noun: str, where: str) -> Target:
    """The one blocked target of a kind with no site in `where`.

    It keeps the kind in the profile, so the generator refuses it and names the
    count it found instead of reporting an unknown mutation.
    """
    return Target(
        summary=f"no {noun} site in {where}",
        blocked=f"{where} has no {noun} site (0 found)",
    )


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


def splice_site(
    path: str,
    seed_text: str,
    sites: Sequence,
    index: int,
    needs: str,
    *,
    replacement: str | None = None,
    one_hunk: bool = True,
    expect: tuple[int, str] | None = None,
) -> str:
    """The mutant that replaces the `index`-th (1-based) of `sites` in `seed_text`.

    A site is anything with `start` and `end`; its `replacement` is what goes in
    unless one is given. An index out of range raises `<needs> <index>, found <n>
    site(s)`, a site with a `blocked` reason raises that reason, and the mutant
    must differ from the seed in one hunk unless `one_hunk` is False, as it is
    for a behavior-preserving swap that moves two lines past each other. When
    `expect` is the `(line, text)` the site had when its target was built, a
    site that now sits elsewhere or holds other text raises: an ordinal alone
    would plant the defect at a different site of a tree that has drifted.
    """
    if not 1 <= index <= len(sites):
        raise MutationError(f"{path}: {needs} {index}, found {len(sites)} site(s)")
    site = sites[index - 1]
    if expect is not None:
        found = (site.line, seed_text[site.start : site.end])
        if found != expect:
            raise MutationError(
                f"{path}: {needs} {index} moved: expected {expect[1]!r} at line "
                f"{expect[0]}, found {found[1]!r} at line {found[0]}"
            )
    reason = getattr(site, "blocked", None)
    if reason:
        raise MutationError(f"{path}: {reason}")
    mutant = replace_site(
        seed_text, site, site.replacement if replacement is None else replacement
    )
    if one_hunk:
        require_one_hunk(path, seed_text, mutant)
    return mutant


@dataclass(frozen=True)
class ExactReplace:
    """Replace the one occurrence of `old` in `path` with `new`; one hunk, as ever."""

    path: str
    old: str
    new: str

    def apply(self, tree: dict[str, str]) -> None:
        seed_text = read_file(tree, self.path)
        found = seed_text.count(self.old)
        if found != 1:
            raise MutationError(
                f"{self.path}: expected one occurrence of {self.old!r}, found {found}"
            )
        mutant = seed_text.replace(self.old, self.new)
        require_one_hunk(self.path, seed_text, mutant)
        tree[self.path] = mutant


@dataclass(frozen=True)
class RenameLocal:
    """Rename a local variable of the function `function`, and nothing else.

    Only `ast.Name` nodes inside that function change, so a string, an attribute
    or a keyword argument spelled the same way is left alone. The rename is
    refused when `old` is not assigned in the function, is a parameter, is
    declared global or nonlocal, is used in an f-string, or when `new` already
    occurs in the file.
    """

    path: str
    function: str
    old: str
    new: str

    def apply(self, tree: dict[str, str]) -> None:
        text = read_file(tree, self.path)
        where = f"{self.path}: cannot rename {self.old!r} in {self.function}"
        parsed = parse_or_none(text)
        if parsed is None:
            raise MutationError(f"{where}: the file does not parse")
        functions = [
            node
            for node in ast.walk(parsed)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name == self.function
        ]
        if len(functions) != 1:
            raise MutationError(
                f"{where}: found {len(functions)} functions of that name"
            )
        names = [
            node
            for node in ast.walk(functions[0])
            if isinstance(node, ast.Name) and node.id == self.old
        ]
        self._require_plain_local(where, text, functions[0], names)
        index = SourceIndex(text)
        for start, end in sorted((index.span(node) for node in names), reverse=True):
            text = text[:start] + self.new + text[end:]
        tree[self.path] = text

    def _require_plain_local(
        self, where: str, text: str, function: ast.FunctionDef, names: list[ast.Name]
    ) -> None:
        parameters = {a.arg for a in ast.walk(function.args) if isinstance(a, ast.arg)}
        declared = any(
            isinstance(node, ast.Global | ast.Nonlocal) and self.old in node.names
            for node in ast.walk(function)
        )
        in_fstring = fstring_interior(function)
        stored = any(isinstance(node.ctx, ast.Store) for node in names)
        if not stored or self.old in parameters or declared:
            raise MutationError(f"{where}: it is not a plain local variable")
        if _bound_by_nested_scope(function, self.old):
            raise MutationError(
                f"{where}: a nested function or lambda binds a name spelled the same way"
            )
        if any(id(node) in in_fstring for node in names):
            raise MutationError(f"{where}: it is used inside an f-string")
        if re.search(rf"\b{re.escape(self.new)}\b", text):
            raise MutationError(f"{where}: {self.new!r} already occurs in the file")


def _bound_by_nested_scope(function: ast.AST, name: str) -> bool:
    """True when a function or lambda inside `function` has its own `name`."""
    for scope in ast.walk(function):
        if scope is function or not isinstance(
            scope, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda
        ):
            continue
        if any(a.arg == name for a in ast.walk(scope.args) if isinstance(a, ast.arg)):
            return True
        if any(
            isinstance(node, ast.Name)
            and node.id == name
            and isinstance(node.ctx, ast.Store)
            for node in ast.walk(scope)
        ):
            return True
    return False


@lru_cache(maxsize=32)
def _seed_undefined(seed_text: str) -> frozenset[str]:
    """The names the seed reads and nothing defines, found once for all its sites."""
    return frozenset(undefined_names(seed_text))


def mutant_hazard(seed_text: str, mutant_text: str) -> str | None:
    """Why a mutant of a Python file would crash where its seed runs, or None.

    A mutant that does not parse fails on import, and one that reads a name
    nothing defines fails with a `NameError`; a reviewer reports the crash and
    not the planted defect.
    """
    if parse_or_none(mutant_text) is None and parse_or_none(seed_text) is not None:
        return "the mutant does not parse"
    fresh = undefined_names(mutant_text) - _seed_undefined(seed_text)
    if fresh:
        return (
            f"the mutant reads {', '.join(sorted(fresh))}, "
            "which nothing in the file defines"
        )
    return None


@dataclass(frozen=True)
class OperatorSwap:
    """Replace the `index`-th (1-based) `ast_type` comparison in `path` with `new`.

    `line` and `text` are where that comparison was when the target was built.
    """

    path: str
    index: int
    ast_type: type
    new: str
    line: int
    text: str

    def apply(self, tree: dict[str, str]) -> None:
        seed_text = read_file(tree, self.path)
        token = COMPARISON_TOKENS[self.ast_type]
        tree[self.path] = splice_site(
            self.path,
            seed_text,
            comparison_operator_sites(seed_text, self.ast_type),
            self.index,
            f"swapping `{token}` for `{self.new}` needs `{token}` comparison",
            replacement=self.new,
            expect=(self.line, self.text),
        )


def operator_swap_targets(
    path: str,
    source: str,
    ast_type: type,
    new: str,
    *,
    finding_id_prefix: str,
    keywords: tuple[str, ...],
    severities: Sequence[str],
    provenance: str = "",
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
        return (no_site_target(f"`{token}` comparison", path),)
    ids = finding_ids(finding_id_prefix, path, [site.line for site in sites])
    return tuple(
        make_target(
            f"`{token}` at {path} line {site.line} becomes `{new}`",
            (OperatorSwap(path, index, ast_type, new, site.line, token),),
            finding_id=finding_id,
            keywords=keywords,
            severities=severities,
            provenance=provenance,
            names=anchor_names(*names_around(source, site.start)),
        )
        for index, (site, finding_id) in enumerate(
            zip(sites, ids, strict=True), start=1
        )
    )
