"""Code-defect mutations and seed profiles for correctness-review, concurrency-review and performance-review.

A kind finds its sites in a seed's Python file with a pure finder over the parse
tree (`Rewrite` names the span a site replaces) and plants one defect per site.
`SiteRewrite` applies the one site a target names and refuses any change that
is not one hunk, so a mutant differs from its seed in the planted defect only.
A site whose mutant would not give one unambiguous finding stays in the list as
a blocked target, which keeps every site number stable.

The seeds are the `lv-cr-*`, `lv-cc-*` and `lv-pf-*` fixtures under
`evals/fixtures`; each is read at import and registered with every kind its
lens owns, plus the two behavior-preserving kinds that make clean derivatives.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

from ..core import (
    MutationError,
    MutationKind,
    RenameIdentifier,
    SeedProfile,
    Target,
    read_file,
    register_mutation,
    register_seed,
)
from ._edit import operator_swap_targets, replace_site, require_one_hunk
from ._sites import Site, SourceIndex
from .comparison import LT_TO_LE, lt_to_le_targets

CORRECTNESS = "correctness-review"
CONCURRENCY = "concurrency-review"
PERFORMANCE = "performance-review"

FIXTURES = Path(__file__).resolve().parents[3] / "evals" / "fixtures"

GT_TO_GE = "gt-to-ge"
GE_TO_GT = "ge-to-gt"
LE_TO_LT = "le-to-lt"
DROP_GUARD = "drop-guard"
DROP_ASSIGNMENT = "drop-assignment"
FSTRING_TO_LITERAL = "fstring-to-literal"
INVERT_COMPARISON = "invert-comparison"
DROP_LOCK = "drop-lock"
DROP_AWAIT = "drop-await"
DROP_JOIN = "drop-join"
SWAP_LOCK_ORDER = "swap-lock-order"
DROP_IDEMPOTENCY_GUARD = "drop-idempotency-guard"
DROP_WITH_RESOURCE = "drop-with-resource"
DROP_TIMEOUT = "drop-timeout"
UNBOUND_COLLECTION = "unbound-collection"
DROP_EVICT_GUARD = "drop-evict-guard"
INLINE_HOISTED_QUERY = "inline-hoisted-query"
RENAME_LOCAL = "rename-local"
SWAP_INDEPENDENT = "swap-independent-assignments"

# A reviewer may call a planted defect an error or only a warning; both count.
_SEVERITIES = ("error", "warning")


@dataclass(frozen=True)
class Rewrite(Site):
    """One place a kind can edit: `text[start:end]` becomes `replacement`.

    `anchors` are extra words any correct report of this site contains, such as
    the function or variable it names. `blocked` says why the site cannot give
    one unambiguous label.
    """

    replacement: str = ""
    summary: str = ""
    anchors: tuple[str, ...] = ()
    blocked: str | None = None


Finder = Callable[[str], list[Rewrite]]


@dataclass(frozen=True)
class Kind:
    """A mutation kind: its finder, and the label every site of it carries.

    A kind with no `keywords` preserves behavior: its targets plant no finding.
    """

    name: str
    noun: str
    finder: Finder
    keywords: tuple[str, ...] = ()
    contract: str = ""

    @property
    def plants_finding(self) -> bool:
        return bool(self.keywords)


KINDS: dict[str, Kind] = {}


def _kind(
    name: str,
    noun: str,
    finder: Finder,
    keywords: tuple[str, ...] = (),
    contract: str = "",
) -> None:
    KINDS[name] = Kind(name, noun, finder, keywords, contract)
    register_mutation(MutationKind(name, noun))


def _words(text: str) -> tuple[str, ...]:
    return tuple(text.split(", "))


def _contract(agent: str, heading: str) -> str:
    return f"Contract: plugins/dev-team/agents/{agent}.md § {heading}."


@dataclass(frozen=True)
class SiteRewrite:
    """Apply the `index`-th (1-based) site of `kind` in `path`."""

    path: str
    kind: str
    index: int

    def apply(self, tree: dict[str, str]) -> None:
        seed_text = read_file(tree, self.path)
        sites = KINDS[self.kind].finder(seed_text)
        if not 1 <= self.index <= len(sites):
            raise MutationError(
                f"{self.path}: {self.kind} needs {KINDS[self.kind].noun} "
                f"{self.index}, found {len(sites)} site(s)"
            )
        site = sites[self.index - 1]
        if site.blocked:
            raise MutationError(f"{self.path}: {site.blocked}")
        mutant = replace_site(seed_text, site, site.replacement)
        if KINDS[self.kind].plants_finding:
            # A behavior-preserving swap moves two lines past each other, which a
            # diff reads as two hunks; only a planted defect must be one.
            require_one_hunk(self.path, seed_text, mutant)
        tree[self.path] = mutant


def rewrite_targets(path: str, source: str, kind: Kind) -> tuple[Target, ...]:
    """One target per site `kind` finds in the seed's Python file `path`.

    Each planting target's finding id is `<kind>-<file stem>-line-<line>`, with
    `-<n>` added when a line holds several sites. A seed with no site gets one
    blocked target, so the generator refuses the mutation and says so.
    """
    sites = kind.finder(source)
    if not sites:
        return (
            Target(
                summary=f"no {kind.noun} in {path}",
                blocked=f"{path} has no {kind.noun} site (0 found)",
            ),
        )
    stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    on_line = Counter(site.line for site in sites)
    seen: Counter[int] = Counter()
    targets = []
    for index, site in enumerate(sites, start=1):
        seen[site.line] += 1
        suffix = f"-{seen[site.line]}" if on_line[site.line] > 1 else ""
        summary = f"{site.summary} ({path} line {site.line})"
        if site.blocked:
            targets.append(Target(summary=summary, blocked=site.blocked))
        elif kind.plants_finding:
            targets.append(
                Target(
                    summary=summary,
                    edits=(SiteRewrite(path, kind.name, index),),
                    finding_id=f"{kind.name}-{stem}-line-{site.line}{suffix}",
                    keywords=(*kind.keywords, *site.anchors),
                    match={"severityAnyOf": list(_SEVERITIES)},
                    provenance=kind.contract,
                )
            )
        else:
            targets.append(
                Target(summary=summary, edits=(SiteRewrite(path, kind.name, index),))
            )
    return tuple(targets)


# --- parse-tree helpers ---------------------------------------------------------


class _Source:
    """A parsed seed: its tree, line index and each node's parent."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.tree = ast.parse(text)
        self.index = SourceIndex(text)
        self.parents = {
            child: node
            for node in ast.walk(self.tree)
            for child in ast.iter_child_nodes(node)
        }

    def line_span(self, first: int, last: int) -> tuple[int, int]:
        """The offsets of whole lines `first` to `last`, newline included."""
        return self.index.offset(first, 0), self.index.offset(last + 1, 0)

    def lines(self, first: int, last: int) -> list[str]:
        return self.index.lines[first - 1 : last]

    def function_of(
        self, node: ast.AST
    ) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
        while node in self.parents:
            node = self.parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node
        return None

    def block_of(self, stmt: ast.stmt) -> list[ast.stmt] | None:
        """The `body` or `finalbody` list that holds `stmt`; None for an `elif` or `else`."""
        parent = self.parents.get(stmt)
        for attr in ("body", "finalbody"):
            block = getattr(parent, attr, None)
            if isinstance(block, list) and stmt in block:
                return block
        return None

    def statements(self, *kinds: type) -> list[ast.stmt]:
        """Every statement of the given types that sits in a body list, in source order."""
        found = [
            node
            for node in ast.walk(self.tree)
            if isinstance(node, kinds) and self.block_of(node) is not None
        ]
        return sorted(found, key=lambda node: (node.lineno, node.col_offset))


def _sites(finder: Callable[[_Source], list[Rewrite]]) -> Finder:
    """A finder over text: a text that does not parse has no sites."""

    def find(text: str) -> list[Rewrite]:
        try:
            return finder(_Source(text))
        except (SyntaxError, ValueError, RecursionError):
            return []

    return find


def _function_name(source: _Source, node: ast.AST) -> str:
    function = source.function_of(node)
    return function.name if function else "module level"


def _drop_lines(source: _Source, node: ast.stmt, summary: str, **extra) -> Rewrite:
    start, end = source.line_span(node.lineno, node.end_lineno)
    return Rewrite(node.lineno, start, end, "", summary, **extra)


def _names(node: ast.AST, ctx: type) -> set[str]:
    return {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ctx)
    }


# --- correctness: boundary swaps (the helpers comparison.py already provides) ---


def _boundary_targets(ast_type: type, new: str, keywords: tuple[str, ...]):
    def targets(path: str, source: str) -> tuple[Target, ...]:
        return operator_swap_targets(
            path,
            source,
            ast_type,
            new,
            finding_id_prefix=_BOUNDARY_NAMES[ast_type],
            keywords=keywords,
            match={"severityAnyOf": list(_SEVERITIES)},
        )

    return targets


_BOUNDARY_NAMES = {ast.Gt: GT_TO_GE, ast.GtE: GE_TO_GT, ast.LtE: LE_TO_LT}
_BOUNDARY_COMMON = ("off-by-one", "boundary")
_BOUNDARY_TARGETS = {
    GT_TO_GE: _boundary_targets(
        ast.Gt, ">=", (">=", *_BOUNDARY_COMMON, "inclusive", "greater than or equal")
    ),
    GE_TO_GT: _boundary_targets(
        ast.GtE, ">", (">", *_BOUNDARY_COMMON, "exclusive", "strict", "greater than")
    ),
    LE_TO_LT: _boundary_targets(
        ast.LtE, "<", ("<", *_BOUNDARY_COMMON, "exclusive", "strict", "less than")
    ),
}
for _name, _noun in (
    (GT_TO_GE, "comparison"),
    (GE_TO_GT, "comparison"),
    (LE_TO_LT, "comparison"),
):
    register_mutation(MutationKind(_name, _noun))


# --- correctness: guards, assignments, interpolation, polarity --------------------


def _raise_guards(source: _Source) -> list[Rewrite]:
    sites = []
    for node in source.statements(ast.If):
        if (
            node.orelse
            or len(node.body) != 1
            or not isinstance(node.body[0], ast.Raise)
        ):
            continue
        name = _function_name(source, node)
        site = _drop_lines(
            source,
            node,
            f"the `if` guard that raises is removed from `{name}`",
            anchors=(name,),
        )
        if len(source.block_of(node)) == 1:
            site = _blocked(site, "the guard is the only statement of its block")
        sites.append(site)
    return sites


def _blocked(site: Rewrite, reason: str) -> Rewrite:
    return Rewrite(
        site.line,
        site.start,
        site.end,
        site.replacement,
        site.summary,
        site.anchors,
        reason,
    )


def _dropped_assignments(source: _Source) -> list[Rewrite]:
    sites = []
    for node in source.statements(ast.Assign, ast.AugAssign):
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        if isinstance(node, ast.Assign) and len(node.targets) != 1:
            continue
        if not isinstance(target, ast.Name):
            continue
        function = source.function_of(node)
        if function is None:
            continue
        name = target.id
        site = _drop_lines(
            source,
            node,
            f"the assignment to `{name}` is removed from `{function.name}`",
            anchors=(name, function.name),
        )
        reason = _assignment_block_reason(source, node, function, name)
        sites.append(_blocked(site, reason) if reason else site)
    return sites


def _assignment_block_reason(
    source: _Source, node: ast.stmt, function: ast.AST, name: str
) -> str | None:
    if len(source.block_of(node)) == 1:
        return "the assignment is the only statement of its block"
    bound_before = name in {
        arg.arg for arg in ast.walk(function.args) if isinstance(arg, ast.arg)
    }
    reads, loop = [], None
    for child in ast.walk(function):
        if isinstance(child, ast.Name) and child.id == name:
            if isinstance(child.ctx, ast.Store) and child.lineno < node.lineno:
                bound_before = True
            if isinstance(child.ctx, ast.Load):
                reads.append(child)
    ancestor = source.parents.get(node)
    while ancestor is not None and ancestor is not function:
        if isinstance(ancestor, (ast.For, ast.While)):
            loop = ancestor
        ancestor = source.parents.get(ancestor)
    read_after = any(
        read.lineno > node.end_lineno
        or (loop is not None and loop.lineno <= read.lineno <= loop.end_lineno)
        for read in reads
    )
    if not bound_before:
        return f"`{name}` is first bound here, so removing it raises NameError, not a stale value"
    if not read_after:
        return f"`{name}` is not read after this statement, so removing it changes nothing visible"
    return None


def _interpolations(source: _Source) -> list[Rewrite]:
    nested = {
        id(inner)
        for joined in ast.walk(source.tree)
        if isinstance(joined, ast.JoinedStr)
        for inner in ast.walk(joined)
        if inner is not joined
    }
    sites = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.JoinedStr) or id(node) in nested:
            continue
        if not any(isinstance(part, ast.FormattedValue) for part in node.values):
            continue
        start = source.index.span(node)[0]
        text = source.text[start : start + 2]
        name = _function_name(source, node)
        site = Rewrite(
            node.lineno,
            start,
            start + 1,
            "",
            f"the `f` prefix is removed from a string in `{name}`",
            anchors=(name,),
        )
        sites.append(
            site
            if text[:1] in "fF" and text[1:] in {'"', "'"}
            else _blocked(site, 'the string is not a plain `f"..."` literal')
        )
    return sorted(sites, key=lambda site: site.start)


_INVERSE = {
    ast.Eq: ("==", "!="),
    ast.NotEq: ("!=", "=="),
    ast.Is: ("is", "is not"),
    ast.IsNot: ("is not", "is"),
    ast.In: ("in", "not in"),
    ast.NotIn: ("not in", "in"),
}
_OPERATOR_TOKEN = re.compile(r"!=|==|\bis\s+not\b|\bis\b|\bnot\s+in\b|\bin\b")


def _inverted_tests(source: _Source) -> list[Rewrite]:
    sites = []
    for node in ast.walk(source.tree):
        test = (
            getattr(node, "test", None)
            if isinstance(node, (ast.If, ast.While, ast.IfExp))
            else None
        )
        if (
            not isinstance(test, ast.Compare)
            or len(test.ops) != 1
            or type(test.ops[0]) not in _INVERSE
        ):
            continue
        old, new = _INVERSE[type(test.ops[0])]
        gap_start = source.index.span(test.left)[1]
        gap_end = source.index.span(test.comparators[0])[0]
        found = _OPERATOR_TOKEN.search(source.text[gap_start:gap_end])
        if found is None or re.sub(r"\s+", " ", found.group()) != old:
            continue
        name = _function_name(source, node)
        sites.append(
            Rewrite(
                test.lineno,
                gap_start + found.start(),
                gap_start + found.end(),
                new,
                f"`{old}` becomes `{new}` in a condition of `{name}`",
                anchors=(name,),
            )
        )
    return sorted(sites, key=lambda site: site.start)


# --- behavior-preserving: independent assignments swap places ---------------------

_PURE_NODES = (
    ast.Name,
    ast.Constant,
    ast.Attribute,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.JoinedStr,
    ast.FormattedValue,
    ast.Tuple,
    ast.List,
    ast.expr_context,
    ast.operator,
    ast.unaryop,
    ast.boolop,
    ast.cmpop,
)
_PURE_CALLS = {"len", "min", "max", "abs", "round", "str", "int", "float", "bool"}


def _is_pure(value: ast.expr) -> bool:
    return all(
        isinstance(node, _PURE_NODES)
        or (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _PURE_CALLS
        )
        for node in ast.walk(value)
    )


def _simple_assignment(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.lineno == node.end_lineno
        and _is_pure(node.value)
    )


def _swappable_pairs(source: _Source) -> list[Rewrite]:
    sites = []
    for block in {
        id(b): b for b in map(source.block_of, source.statements(ast.Assign)) if b
    }.values():
        for first, second in pairwise(block):
            if not (_simple_assignment(first) and _simple_assignment(second)):
                continue
            if second.lineno != first.end_lineno + 1:
                continue
            a, b = first.targets[0].id, second.targets[0].id
            if (
                a == b
                or a in _names(second.value, ast.Load)
                or b in _names(first.value, ast.Load)
            ):
                continue
            start, end = source.line_span(first.lineno, second.lineno)
            one, two = source.lines(first.lineno, second.lineno)
            if not two.endswith(("\n", "\r")):
                continue
            sites.append(
                Rewrite(
                    first.lineno,
                    start,
                    end,
                    two + one,
                    f"the independent assignments to `{a}` and `{b}` swap places",
                )
            )
    return sorted(sites, key=lambda site: site.start)


# --- statements that guard or release: shared by the concurrency and performance kinds ---


def _dedented(source: _Source, first: int, last: int, delta: int) -> str | None:
    """Lines `first` to `last` moved `delta` columns left; None when that would change a string."""
    lines = source.lines(first, last)
    for line in lines:
        if line.strip() and not line.startswith(" " * delta):
            return None
    return "".join(line[delta:] if line.strip() else line for line in lines)


def _spans_lines(node: ast.AST) -> bool:
    """True when the subtree holds a multi-line string, which a dedent would alter."""
    return any(
        isinstance(child, (ast.Constant, ast.JoinedStr))
        and getattr(child, "end_lineno", 0) != getattr(child, "lineno", 0)
        and (isinstance(child, ast.JoinedStr) or isinstance(child.value, str))
        for child in ast.walk(node)
    )


def _unwrapped_block(
    source: _Source, node: ast.With | ast.AsyncWith
) -> tuple[str, str | None]:
    """The block's body without its `with` line, and why that cannot be built (else None)."""
    header = source.lines(node.lineno, node.lineno)[0]
    if not header.rstrip().endswith(":"):
        return "", "the `with` header spans several lines or ends in a comment"
    if _spans_lines(node):
        return "", "the block holds a multi-line string that a dedent would alter"
    delta = node.body[0].col_offset - node.col_offset
    body = _dedented(source, node.lineno + 1, node.end_lineno, delta)
    if body is None:
        return "", "a line of the block is indented less than its body"
    return body, None


# --- concurrency -----------------------------------------------------------------

_LOCKISH = re.compile(r"(?i)lock|mutex")
_IDEMPOTENCY = re.compile(
    r"(?i)seen|processed|already|duplicate|dedup|idempot|handled|applied|completed"
)
_WAITS = {"join", "result"}


def _lock_blocks(source: _Source) -> list[Rewrite]:
    sites = []
    for node in source.statements(ast.With, ast.AsyncWith):
        held = [ast.unparse(item.context_expr) for item in node.items]
        if len(held) != 1 or not _LOCKISH.search(held[0]):
            continue
        name = _function_name(source, node)
        start, end = source.line_span(node.lineno, node.end_lineno)
        body, reason = _unwrapped_block(source, node)
        site = Rewrite(
            node.lineno,
            start,
            end,
            body,
            f"`with {held[0]}` is removed from `{name}`, so its body runs unlocked",
            anchors=(name, held[0]),
        )
        read_modify_write = len(node.body) >= 2 or isinstance(
            node.body[0], ast.AugAssign
        )
        if not read_modify_write:
            reason = (
                "the guarded body is one plain statement, so no race is unambiguous"
            )
        if _under_lock(source, node):
            reason = "an enclosing lock still guards the body"
        sites.append(_blocked(site, reason) if reason else site)
    return sites


def _under_lock(source: _Source, node: ast.stmt) -> bool:
    """True when another `with <lock>` encloses `node` in the same function."""
    outer = source.parents.get(node)
    while outer is not None and not isinstance(
        outer, (ast.FunctionDef, ast.AsyncFunctionDef)
    ):
        if isinstance(outer, (ast.With, ast.AsyncWith)) and any(
            _LOCKISH.search(ast.unparse(item.context_expr)) for item in outer.items
        ):
            return True
        outer = source.parents.get(outer)
    return False


def _awaited_calls(source: _Source) -> list[Rewrite]:
    sites = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Await) or not isinstance(node.value, ast.Call):
            continue
        start, _ = source.index.span(node)
        value_start, _ = source.index.span(node.value)
        name = _function_name(source, node)
        callee = ast.unparse(node.value.func)
        site = Rewrite(
            node.lineno,
            start,
            value_start,
            "",
            f"`await` is removed from the call to `{callee}` in `{name}`",
            anchors=(name, callee),
        )
        if not re.fullmatch(r"await\s+", source.text[start:value_start]):
            site = _blocked(site, "the awaited call is parenthesized")
        sites.append(site)
    return sorted(sites, key=lambda site: site.start)


def _is_wait(node: ast.stmt) -> bool:
    """A bare `thread.join()` or `future.result()` statement."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Attribute)
        and node.value.func.attr in _WAITS
        and not node.value.args
        and not isinstance(node.value.func.value, ast.Constant)
    )


def _joins(source: _Source) -> list[Rewrite]:
    sites = []
    for node in source.statements(ast.Expr, ast.For):
        loop_of_waits = (
            isinstance(node, ast.For) and len(node.body) == 1 and _is_wait(node.body[0])
        )
        parent = source.parents.get(node)
        lone_wait = _is_wait(node) and not (
            isinstance(parent, ast.For) and len(parent.body) == 1
        )
        if not (loop_of_waits or lone_wait):
            continue
        name = _function_name(source, node)
        waited = ast.unparse((node.body[0] if loop_of_waits else node).value.func.value)
        site = _drop_lines(
            source,
            node,
            f"the wait on `{waited}` is removed from `{name}`",
            anchors=(name, waited),
        )
        if len(source.block_of(node)) == 1:
            site = _blocked(site, "the wait is the only statement of its block")
        sites.append(site)
    return sites


def _lock_pair(node: ast.stmt) -> tuple[ast.expr, ast.expr] | None:
    """The two lock expressions a `with` takes, nested or comma-separated, in order."""
    if not isinstance(node, (ast.With, ast.AsyncWith)):
        return None
    if len(node.items) == 2:
        pair = [item.context_expr for item in node.items]
    elif len(node.items) == 1 and node.body and isinstance(node.body[0], type(node)):
        inner = node.body[0]
        if len(inner.items) != 1 or inner.lineno != node.lineno + 1:
            return None
        pair = [node.items[0].context_expr, inner.items[0].context_expr]
    else:
        return None
    if any(not _LOCKISH.search(ast.unparse(expr)) for expr in pair):
        return None
    return pair[0], pair[1]


def _lock_orders(source: _Source) -> list[Rewrite]:
    pairs = [
        (node, pair)
        for node in source.statements(ast.With, ast.AsyncWith)
        if (pair := _lock_pair(node))
    ]
    order = Counter(tuple(map(ast.unparse, pair)) for _, pair in pairs)
    sites = []
    for node, (outer, inner) in pairs:
        first, second = ast.unparse(outer), ast.unparse(inner)
        start = source.index.span(outer)[0]
        end = source.index.span(inner)[1]
        between = source.text[source.index.span(outer)[1] : source.index.span(inner)[0]]
        name = _function_name(source, node)
        site = Rewrite(
            node.lineno,
            start,
            end,
            second + between + first,
            f"`{name}` takes `{second}` before `{first}`, the reverse of its other callers",
            anchors=(name, first, second),
        )
        if order[(first, second)] < 2:
            site = _blocked(
                site,
                "no other site takes these locks in this order, so a swap is not inconsistent",
            )
        sites.append(site)
    return sorted(sites, key=lambda site: site.start)


def _idempotency_guards(source: _Source) -> list[Rewrite]:
    sites = []
    for node in source.statements(ast.If):
        if (
            node.orelse
            or len(node.body) != 1
            or not isinstance(node.body[0], (ast.Return, ast.Continue))
            or not _IDEMPOTENCY.search(ast.unparse(node.test))
        ):
            continue
        name = _function_name(source, node)
        site = _drop_lines(
            source,
            node,
            f"the duplicate check is removed from `{name}`",
            anchors=(name,),
        )
        if len(source.block_of(node)) == 1:
            site = _blocked(site, "the check is the only statement of its block")
        sites.append(site)
    return sites


# --- performance -------------------------------------------------------------------

_OPENERS = {"open", "urlopen", "ZipFile"}
_HTTP_VERBS = {"get", "post", "put", "delete", "request"}
_TIMED_CALLS = {
    "urlopen",
    "create_connection",
    "HTTPConnection",
    "HTTPSConnection",
    "SMTP",
    "SMTP_SSL",
}
# The keyword that bounds each collection, and the value that removes the bound.
_BOUNDS = {
    "deque": ("maxlen", "None"),
    "lru_cache": ("maxsize", "None"),
    "Queue": ("maxsize", "0"),
    "LifoQueue": ("maxsize", "0"),
    "PriorityQueue": ("maxsize", "0"),
}
_EVICTION = re.compile(r"pop|del |clear|evict")
_QUERY_ATTRS = {"execute", "fetchone", "fetchall", "read_text", "read_bytes"}


def _callee(call: ast.Call) -> str:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _opened_resources(source: _Source) -> list[Rewrite]:
    sites = []
    for node in source.statements(ast.With):
        item = node.items[0]
        call = item.context_expr
        if len(node.items) != 1 or not isinstance(call, ast.Call):
            continue
        if not isinstance(item.optional_vars, ast.Name):
            continue
        callee = _callee(call)
        if callee == "closing" and call.args:
            held = ast.get_source_segment(source.text, call.args[0])
        elif callee in _OPENERS:
            held = ast.get_source_segment(source.text, call)
        else:
            continue
        name = _function_name(source, node)
        start, end = source.line_span(node.lineno, node.end_lineno)
        body, reason = _unwrapped_block(source, node)
        indent = " " * node.col_offset
        site = Rewrite(
            node.lineno,
            start,
            end,
            f"{indent}{item.optional_vars.id} = {held}\n{body}",
            f"`{item.optional_vars.id}` is opened without `with` in `{name}`, so nothing closes it",
            anchors=(name, item.optional_vars.id),
        )
        sites.append(_blocked(site, reason) if reason else site)
    return sites


def _timed_calls(source: _Source) -> list[Rewrite]:
    sites = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        timeout = next((kw for kw in node.keywords if kw.arg == "timeout"), None)
        if timeout is None:
            continue
        callee = _callee(node)
        receiver = getattr(getattr(node.func, "value", None), "id", "")
        if callee not in _TIMED_CALLS and not (
            callee in _HTTP_VERBS and receiver in {"requests", "session"}
        ):
            continue
        operands = sorted(
            [*node.args, *node.keywords], key=lambda n: (n.lineno, n.col_offset)
        )
        position = operands.index(timeout)
        name = _function_name(source, node)
        end = source.index.span(timeout)[1]
        start = source.index.span(operands[position - 1])[1] if position else end
        site = Rewrite(
            timeout.lineno,
            start,
            end,
            "",
            f"the timeout is removed from the call to `{callee}` in `{name}`",
            anchors=(name, callee),
        )
        if not position:
            site = _blocked(site, "the timeout is the call's only argument")
        sites.append(site)
    return sorted(sites, key=lambda site: site.start)


def _bounded_collections(source: _Source) -> list[Rewrite]:
    sites = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call) or _callee(node) not in _BOUNDS:
            continue
        keyword, unbounded = _BOUNDS[_callee(node)]
        bound = next((kw for kw in node.keywords if kw.arg == keyword), None)
        if bound is None:
            continue
        start, end = source.index.span(bound.value)
        name = _function_name(source, node)
        site = Rewrite(
            bound.lineno,
            start,
            end,
            unbounded,
            f"`{_callee(node)}` loses its `{keyword}` bound in `{name}`",
            anchors=(name, _callee(node), keyword),
        )
        if _callee(node) == "lru_cache":
            site = _blocked(
                site, "ruff rewrites an unbounded `lru_cache` to `functools.cache`"
            )
        sites.append(site)
    return sorted(sites, key=lambda site: site.start)


def _eviction_guards(source: _Source) -> list[Rewrite]:
    sites = []
    for node in source.statements(ast.If, ast.While):
        tested = ast.unparse(node.test)
        if (
            node.orelse
            or "len(" not in tested
            or not isinstance(node.test, ast.Compare)
            or not any(isinstance(op, (ast.Gt, ast.GtE)) for op in node.test.ops)
            or not _EVICTION.search(ast.unparse(ast.Module(node.body, [])))
        ):
            continue
        name = _function_name(source, node)
        site = _drop_lines(
            source,
            node,
            f"the eviction that keeps a collection bounded is removed from `{name}`",
            anchors=(name,),
        )
        if len(source.block_of(node)) == 1:
            site = _blocked(site, "the eviction is the only statement of its block")
        sites.append(site)
    return sites


def _hoisted_queries(source: _Source) -> list[Rewrite]:
    sites = []
    for function in ast.walk(source.tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        stores = Counter(
            node.id
            for node in ast.walk(function)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
        )
        for node in ast.walk(function):
            if not (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and stores[node.targets[0].id] == 1
                and any(
                    isinstance(call, ast.Call) and _callee(call) in _QUERY_ATTRS
                    for call in ast.walk(node.value)
                )
            ):
                continue
            sites.extend(_inlined_reads(source, function, node))
    return sorted({site.start: site for site in sites}.values(), key=lambda s: s.start)


def _inlined_reads(
    source: _Source, function: ast.AST, assign: ast.Assign
) -> list[Rewrite]:
    """One site per read of the assigned name inside a loop that follows the assignment."""
    name = assign.targets[0].id
    text = ast.get_source_segment(source.text, assign.value)
    if not isinstance(assign.value, (ast.Call, ast.Subscript, ast.Attribute)):
        text = f"({text})"
    sites = []
    for loop in ast.walk(function):
        if (
            not isinstance(loop, (ast.For, ast.While))
            or loop.lineno <= assign.end_lineno
        ):
            continue
        rebound = {
            child.id
            for child in ast.walk(loop)
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store)
        }
        for read in (n for stmt in loop.body for n in ast.walk(stmt)):
            if not (
                isinstance(read, ast.Name)
                and read.id == name
                and isinstance(read.ctx, ast.Load)
            ):
                continue
            start, end = source.index.span(read)
            site = Rewrite(
                read.lineno,
                start,
                end,
                text,
                f"the value of `{name}`, queried once before the loop, is queried on every pass",
                anchors=(function.name, name),
            )
            if assign.lineno != assign.end_lineno:
                site = _blocked(site, "the query spans several lines")
            elif _names(assign.value, ast.Load) & rebound:
                site = _blocked(site, "the query depends on a name the loop rebinds")
            sites.append(site)
    return sites


_CORRECTNESS = _contract(CORRECTNESS, "Detect")
_kind(
    DROP_GUARD,
    "guard",
    _sites(_raise_guards),
    _words("guard, validat, check, raise, reject, missing, precondition"),
    _CORRECTNESS + " Category 3, missing guard/validation branch.",
)
_kind(
    DROP_ASSIGNMENT,
    "assignment",
    _sites(_dropped_assignments),
    _words("assign, never, stale, missing, not updated, update, initial"),
    _CORRECTNESS + " Category 1, missing/incomplete assignment.",
)
_kind(
    FSTRING_TO_LITERAL,
    "f-string",
    _sites(_interpolations),
    _words("f-string, interpolat, literal, placeholder, format, {, braces"),
    _CORRECTNESS + " Category 2, literal-vs-interpolation errors.",
)
_kind(
    INVERT_COMPARISON,
    "condition",
    _sites(_inverted_tests),
    _words("invert, condition, negat, polarity, opposite, backwards, reversed, wrong"),
    _CORRECTNESS + " Category 5, inverted or incomplete conditionals.",
)
_CONCURRENCY = _contract(CONCURRENCY, "Detect")
_kind(
    DROP_LOCK,
    "lock",
    _sites(_lock_blocks),
    _words("lock, race, atomic, synchroniz, thread, concurren, unprotected, shared"),
    _CONCURRENCY + " Race conditions, and Shared state safety.",
)
_kind(
    DROP_AWAIT,
    "awaited call",
    _sites(_awaited_calls),
    _words("await, unawaited, not awaited, coroutine, dangling, fire-and-forget"),
    _CONCURRENCY + " Async/concurrent task pitfalls, dangling async operations.",
)
_kind(
    DROP_JOIN,
    "wait",
    _sites(_joins),
    _words("join, wait, thread, race, finish, complete, before, result"),
    _CONCURRENCY + " Async/concurrent task pitfalls, dangling async operations.",
)
_kind(
    SWAP_LOCK_ORDER,
    "lock pair",
    _sites(_lock_orders),
    _words("deadlock, lock order, ordering, inconsistent, nested, acquire, order"),
    _CONCURRENCY + " Resource ordering, nested locks in inconsistent order.",
)
_kind(
    DROP_IDEMPOTENCY_GUARD,
    "duplicate check",
    _sites(_idempotency_guards),
    _words("idempot, duplicate, retry, twice, replay, dedup, more than once, again"),
    _CONCURRENCY + " Idempotency, side effects in retry-able operations.",
)
_PERFORMANCE = _contract(PERFORMANCE, "Detect")
_kind(
    DROP_WITH_RESOURCE,
    "opened resource",
    _sites(_opened_resources),
    _words("close, leak, context manager, with, unclosed, handle, resource, finally"),
    _PERFORMANCE + " Resource leaks, missing `with` for resource cleanup.",
)
_kind(
    DROP_TIMEOUT,
    "timed call",
    _sites(_timed_calls),
    _words("timeout, hang, block, indefinite, deadline, unbounded wait"),
    _PERFORMANCE + " Timeouts and degradation, network calls without timeout.",
)
_kind(
    UNBOUND_COLLECTION,
    "bounded collection",
    _sites(_bounded_collections),
    _words("unbounded, bound, grow, evict, limit, memory, maxsize, maxlen, leak"),
    _PERFORMANCE + " Unbounded growth, caches and queues without size limits.",
)
_kind(
    DROP_EVICT_GUARD,
    "eviction",
    _sites(_eviction_guards),
    _words("evict, unbounded, grow, bound, limit, memory, size, leak"),
    _PERFORMANCE + " Unbounded growth, caches without size limits or eviction.",
)
_kind(
    INLINE_HOISTED_QUERY,
    "loop read",
    _sites(_hoisted_queries),
    _words(
        "loop, n+1, each iteration, every iteration, repeated, per item, hoist, query, batch"
    ),
    _PERFORMANCE + " N+1 patterns, database queries inside loops.",
)
_kind(SWAP_INDEPENDENT, "independent assignment pair", _sites(_swappable_pairs))
register_mutation(MutationKind(RENAME_LOCAL, "rename"))

CORRECTNESS_KINDS = (DROP_GUARD, DROP_ASSIGNMENT, FSTRING_TO_LITERAL, INVERT_COMPARISON)
CLEAN_KINDS = (SWAP_INDEPENDENT,)


def _comparison_contract(name: str) -> str:
    return _CORRECTNESS + " Category 4, boundary-condition / off-by-one omission."


def code_profile(
    stem: str,
    lens: str,
    path: str,
    source: str,
    renames: tuple[tuple[str, str], ...] = (),
) -> SeedProfile:
    """The profile of one clean seed: every kind its lens owns, plus the clean kinds."""
    targets: dict[str, tuple[Target, ...]] = {}
    if lens == CORRECTNESS:
        targets[LT_TO_LE] = _with_contract(
            lt_to_le_targets(path, source), _comparison_contract(LT_TO_LE)
        )
        for name, build in _BOUNDARY_TARGETS.items():
            targets[name] = _with_contract(
                build(path, source), _comparison_contract(name)
            )
    for name in (*_LENS_KINDS.get(lens, ()), *CLEAN_KINDS):
        targets[name] = rewrite_targets(path, source, KINDS[name])
    targets[RENAME_LOCAL] = _rename_targets(renames)
    return SeedProfile(stem=stem, agent=lens, targets=targets, verdicts=(None, None))


def _with_contract(targets: tuple[Target, ...], contract: str) -> tuple[Target, ...]:
    return tuple(
        replace(t, provenance=contract) if t.finding_id else t for t in targets
    )


def _rename_targets(renames: tuple[tuple[str, str], ...]) -> tuple[Target, ...]:
    if not renames:
        return (
            Target("no rename chosen", blocked="the seed names no local to rename"),
        )
    return tuple(
        Target(
            f"the local `{old}` is renamed to `{new}`, behavior unchanged",
            edits=(RenameIdentifier(old, new),),
        )
        for old, new in renames
    )


_LENS_KINDS: dict[str, tuple[str, ...]] = {
    CORRECTNESS: CORRECTNESS_KINDS,
    CONCURRENCY: (
        DROP_LOCK,
        DROP_AWAIT,
        DROP_JOIN,
        SWAP_LOCK_ORDER,
        DROP_IDEMPOTENCY_GUARD,
    ),
    PERFORMANCE: (
        DROP_WITH_RESOURCE,
        DROP_TIMEOUT,
        UNBOUND_COLLECTION,
        DROP_EVICT_GUARD,
        INLINE_HOISTED_QUERY,
    ),
}


# --- the seeds ------------------------------------------------------------------------
# Each seed is a clean directory fixture with one Python file. `renames` are the
# locals a behavior-preserving derivative renames; the test of this module checks
# that each old name is used and each new one is free.

_CORPUS: tuple[tuple[str, str, str, tuple[tuple[str, str], ...]], ...] = (
    ("lv-cr-billing", CORRECTNESS, "billing.py", (("total", "amount"), ("name", "product"))),
    ("lv-cr-inventory", CORRECTNESS, "inventory.py", (("plan", "orders"), ("on_hand", "available"))),
    ("lv-cr-scheduling", CORRECTNESS, "scheduling.py", (("candidate", "window"), ("existing", "taken"))),
    ("lv-cr-pagination", CORRECTNESS, "pagination.py", (("current", "chunk"), ("links", "nav"))),
    ("lv-cr-ratelimit", CORRECTNESS, "ratelimit.py", (("recent", "fresh"), ("used", "consumed"))),
    ("lv-cr-shipping", CORRECTNESS, "shipping.py", (("extra_kg", "further_kg"), ("parcels", "packages"))),
    ("lv-cr-grading", CORRECTNESS, "grading.py", (("curved", "adjusted"), ("passed", "passing"))),
    ("lv-cr-ledger", CORRECTNESS, "ledger.py", (("rows", "lines"), ("text", "message"))),
    ("lv-cc-metrics", CONCURRENCY, "metrics.py", (("readers", "samplers"), ("handlers", "routes"))),
    ("lv-cc-sessions", CONCURRENCY, "sessions.py", (("dead", "stale"), ("entry", "record"))),
    ("lv-cc-jobqueue", CONCURRENCY, "jobqueue.py", (("skipped", "was_cancelled"), ("outcome", "produced"))),
    ("lv-cc-transfers", CONCURRENCY, "transfers.py", (("low", "lower_id"), ("workers", "runners"))),
    ("lv-cc-loader", CONCURRENCY, "loader.py", (("before", "earlier"), ("had", "existed"))),
    ("lv-cc-booking", CONCURRENCY, "booking.py", (("stale", "orphaned"), ("owner", "holder"))),
    ("lv-cc-webhooks", CONCURRENCY, "webhooks.py", (("pending", "waiting"), ("delivery_id", "event_id"))),
    ("lv-cc-throttle", CONCURRENCY, "throttle.py", (("gained", "refilled"), ("who", "caller"))),
    ("lv-pf-catalog", PERFORMANCE, "catalog.py", (("chunk", "piece"), ("changed", "updated"))),
    ("lv-pf-export", PERFORMANCE, "export.py", (("handle", "stream"), ("writer", "csv_writer"))),
    ("lv-pf-pricing", PERFORMANCE, "pricing.py", (("converted", "exchanged"), ("reduced", "lowered"))),
    ("lv-pf-ingest", PERFORMANCE, "ingest.py", (("labelled", "tagged"), ("body", "payload"))),
    ("lv-pf-assets", PERFORMANCE, "assets.py", (("data", "payload"), ("handle", "stream"))),
    ("lv-pf-directory", PERFORMANCE, "directory.py", (("teams", "groups"), ("admin_level", "top_level"))),
    ("lv-pf-notify", PERFORMANCE, "notify.py", (("batch", "drained"), ("body", "encoded"))),
    ("lv-pf-rollup", PERFORMANCE, "rollup.py", (("totals", "sums"), ("writer", "csv_writer"))),
)  # fmt: skip


def _register_corpus() -> None:
    for stem, lens, filename, renames in _CORPUS:
        seed = FIXTURES / stem / filename
        if seed.is_file():
            source = seed.read_text(encoding="utf-8")
            register_seed(code_profile(stem, lens, filename, source, renames))


_register_corpus()
