"""Code-defect mutations and seed profiles for correctness-review, concurrency-review and performance-review.

A kind finds its sites in a seed's Python file with a pure finder over the parse
tree (`Rewrite` names the span a site replaces) and plants one defect per site.
`SiteRewrite` applies the one site a target names. A planted defect must differ
from its seed in one hunk, so a mutant differs from its seed in the planted
defect only; the behavior-preserving swap of two independent assignments is
exempt, because it moves two lines past each other.
A site whose mutant would not give one unambiguous finding stays in the list as
a blocked target, which keeps every site number stable.

The seeds are the `lv-cr-*`, `lv-cc-*` and `lv-pf-*` fixtures under
`evals/fixtures`; each is read at import and registered with every kind its
lens owns, plus the two behavior-preserving kinds that make clean derivatives.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import pairwise

from ..core import (
    MutationError,
    MutationKind,
    SeedProfile,
    Target,
    read_file,
    register_mutation,
    register_seed,
)
from ._edit import (
    RenameLocal,
    anchor_names,
    finding_ids,
    make_target,
    mutant_hazard,
    no_site_target,
    replace_site,
    require_fixtures_dir,
    splice_site,
)
from ._sites import (
    Site,
    SourceIndex,
    fstring_interior,
    parse_or_none,
    statement_blocks,
)
from ._targets import ERROR_OR_WARNING
from .comparison import LT_TO_LE, boundary_targets, lt_to_le_targets

CORRECTNESS = "correctness-review"
CONCURRENCY = "concurrency-review"
PERFORMANCE = "performance-review"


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
    """Apply the `index`-th (1-based) site of `kind` in `path`.

    `line` and `text` are where that site was when the target was built.
    """

    path: str
    kind: str
    index: int
    line: int
    text: str

    def apply(self, tree: dict[str, str]) -> None:
        seed_text = read_file(tree, self.path)
        kind = KINDS[self.kind]
        # A behavior-preserving swap moves two lines past each other, which a
        # diff reads as two hunks; only a planted defect must be one.
        tree[self.path] = splice_site(
            self.path,
            seed_text,
            kind.finder(seed_text),
            self.index,
            f"{self.kind} needs {kind.noun}",
            one_hunk=kind.plants_finding,
            expect=(self.line, self.text),
        )


def rewrite_targets(path: str, source: str, kind: Kind) -> tuple[Target, ...]:
    """One target per site `kind` finds in the seed's Python file `path`.

    Each planting target's finding id is `<kind>-<file stem>-line-<line>`, with
    `-<n>` added when a line holds several sites. A seed with no site gets one
    blocked target, so the generator refuses the mutation and says so.
    """
    sites = kind.finder(source)
    if not sites:
        return (no_site_target(kind.noun, path),)
    ids = finding_ids(kind.name, path, [site.line for site in sites])
    return tuple(
        make_target(
            f"{site.summary} ({path} line {site.line})",
            (
                SiteRewrite(
                    path, kind.name, index, site.line, source[site.start : site.end]
                ),
            ),
            blocked=site.blocked
            or mutant_hazard(source, replace_site(source, site, site.replacement)),
            finding_id=finding_id if kind.plants_finding else None,
            keywords=kind.keywords,
            severities=ERROR_OR_WARNING,
            provenance=kind.contract,
            names=anchor_names(*site.anchors),
        )
        for index, (site, finding_id) in enumerate(
            zip(sites, ids, strict=True), start=1
        )
    )


# --- parse-tree helpers ---------------------------------------------------------


class _Source:
    """A parsed seed: its tree, line index and each node's parent."""

    def __init__(self, text: str, tree: ast.Module) -> None:
        self.text = text
        self.tree = tree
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
            for block in statement_blocks(self.tree, ("body", "finalbody"))
            for node in block
            if isinstance(node, kinds)
        ]
        return sorted(found, key=lambda node: (node.lineno, node.col_offset))


def _sites(finder: Callable[[_Source], list[Rewrite]]) -> Finder:
    """A finder over text: a text that does not parse has no sites."""

    def find(text: str) -> list[Rewrite]:
        tree = parse_or_none(text)
        return [] if tree is None else finder(_Source(text, tree))

    return find


def _function_name(source: _Source, node: ast.AST) -> str:
    function = source.function_of(node)
    return function.name if function else "module level"


def _drop_lines(source: _Source, node: ast.stmt, summary: str, **extra) -> Rewrite:
    start, end = source.line_span(node.lineno, node.end_lineno)
    return Rewrite(node.lineno, start, end, "", summary, **extra)


def _identifiers(node: ast.AST) -> list[str]:
    """The variable and attribute names in an expression, which a report of it quotes."""
    return [
        child.id if isinstance(child, ast.Name) else child.attr
        for child in ast.walk(node)
        if isinstance(child, ast.Name | ast.Attribute)
    ]


def _names(node: ast.AST, ctx: type) -> set[str]:
    return {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ctx)
    }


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
        if reason := _sole_statement_reason(source.block_of(node), "guard"):
            site = _blocked(site, reason)
        sites.append(site)
    return sites


def _blocked(site: Rewrite, reason: str) -> Rewrite:
    return replace(site, blocked=reason)


def _sole_statement_reason(block: list[ast.stmt], what: str) -> str | None:
    """Why `what` cannot be dropped when it is its block's only statement, else None."""
    if len(block) == 1:
        return f"the {what} is the only statement of its block"
    return None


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
    if reason := _sole_statement_reason(source.block_of(node), "assignment"):
        return reason
    bound_before = name in {
        arg.arg for arg in ast.walk(function.args) if isinstance(arg, ast.arg)
    } or _always_bound_before(source, node, function, name)
    reads, loop = [], None
    for child in ast.walk(function):
        if (
            isinstance(child, ast.Name)
            and child.id == name
            and isinstance(child.ctx, ast.Load)
        ):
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


def _always_bound_before(
    source: _Source, node: ast.stmt, function: ast.AST, name: str
) -> bool:
    """True when a store of `name` runs on every path that reaches `node`.

    A store counts when it is a plain assignment in a block that holds `node` or
    one of its enclosing statements, ahead of it, or when an enclosing loop,
    `with` or handler binds the name. A store in a branch that may be skipped does not.
    """
    current = node
    while current is not function:
        parent = source.parents[current]
        if _binds(parent, current, name) or _stored_ahead(parent, current, name):
            return True
        current = parent
    return False


def _stored_ahead(parent: ast.AST, child: ast.stmt, name: str) -> bool:
    """True when a plain store of `name` precedes `child` in the block of `parent` that holds it."""
    for attr in ("body", "orelse", "finalbody"):
        block = getattr(parent, attr, None)
        if isinstance(block, list) and child in block:
            earlier = block[: block.index(child)]
            if any(_plain_store(stmt, name) for stmt in earlier):
                return True
    return False


def _plain_store(stmt: ast.stmt, name: str) -> bool:
    if isinstance(stmt, ast.Assign):
        targets = stmt.targets
    elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
        targets = [stmt.target]
    else:
        return False
    return any(name in _names(target, ast.Store) for target in targets)


def _binds(parent: ast.AST, child: ast.AST, name: str) -> bool:
    """True when `parent` binds `name` before its body statement `child` runs."""
    if isinstance(parent, (ast.For, ast.AsyncFor)) and child in parent.body:
        return name in _names(parent.target, ast.Store)
    if isinstance(parent, (ast.With, ast.AsyncWith)):
        return any(
            item.optional_vars is not None
            and name in _names(item.optional_vars, ast.Store)
            for item in parent.items
        )
    return isinstance(parent, ast.ExceptHandler) and parent.name == name


# A string literal is one piece of an f-string only when nothing is concatenated to it.
_FSTRING_START = getattr(tokenize, "FSTRING_START", -1)
_FSTRING_END = getattr(tokenize, "FSTRING_END", -1)


def _literal_count(segment: str) -> int:
    """How many adjacent string literals `segment` holds, not counting nested ones."""
    depth = count = 0
    for token in tokenize.generate_tokens(io.StringIO(f"({segment})").readline):
        if token.type == _FSTRING_START:
            count += depth == 0
            depth += 1
        elif token.type == _FSTRING_END:
            depth -= 1
        elif token.type == tokenize.STRING and depth == 0:
            count += 1
    return count


def _interpolations(source: _Source) -> list[Rewrite]:
    nested = fstring_interior(source.tree)
    sites = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.JoinedStr) or id(node) in nested:
            continue
        if not any(isinstance(part, ast.FormattedValue) for part in node.values):
            continue
        start, end = source.index.span(node)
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
        if _literal_count(source.text[start:end]) > 1:
            site = _blocked(site, "the f-string is joined to another string literal")
        elif not (text[:1] in "fF" and text[1:] in {'"', "'"}):
            site = _blocked(site, 'the string is not a plain `f"..."` literal')
        sites.append(site)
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
                source.index.line_of(gap_start + found.start()),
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
    """Lines `first` to `last` moved `delta` columns left; None when a non-blank line is indented less than `delta`."""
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

# A lock name starts a word ("state_lock", "RLock"), so "block" and "clock" do not match.
_LOCKISH = re.compile(r"(?<![A-Za-z])(?i:r?lock|mutex)|(?<=[a-z])(?:Lock|Mutex)")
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
        reason = (
            reason
            or _no_race_reason(source, node, held[0])
            or _sole_user_reason(source, node, held[0])
        )
        sites.append(_blocked(site, reason) if reason else site)
    return sites


_MUTATORS = {
    "append",
    "appendleft",
    "add",
    "clear",
    "discard",
    "extend",
    "insert",
    "pop",
    "popitem",
    "popleft",
    "remove",
    "setdefault",
    "sort",
    "update",
}
_REMOVERS = {"clear", "discard", "pop", "popitem", "popleft", "remove"}


def _root(expr: ast.expr) -> ast.expr:
    while isinstance(expr, (ast.Attribute, ast.Subscript)):
        expr = expr.value
    return expr


def _shared_root(function: ast.AST | None, expr: ast.expr) -> bool:
    """True when `expr` reaches state through `self` or a name the function did not bind."""
    root = _root(expr)
    if not isinstance(root, ast.Name):
        return False
    if root.id == "self":
        return True
    if function is None:
        return True
    bound = {a.arg for a in ast.walk(function.args) if isinstance(a, ast.arg)} | {
        n.id
        for n in ast.walk(function)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    }
    return root.id not in bound


def _own_methods(source: _Source, function: ast.AST | None) -> dict[str, ast.AST]:
    """The methods of the class `function` belongs to, by name."""
    owner = source.parents.get(function)
    if not isinstance(owner, ast.ClassDef):
        return {}
    return {
        member.name: member
        for member in owner.body
        if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _state_changes(
    source: _Source,
    statements: list[ast.stmt],
    *,
    removals_only: bool = False,
    visited: frozenset[str] = frozenset(),
) -> bool:
    """True when the statements store to or delete shared state, or call a mutator on it.

    `removals_only` counts only a `del` and the calls that take an entry out. A
    call of a method of the same class counts when that method's body does.
    """
    for statement in statements:
        function = source.function_of(statement)
        methods = _own_methods(source, function)
        for node in ast.walk(statement):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "self"
                and node.func.attr in methods
                and node.func.attr not in visited
                and _state_changes(
                    source,
                    methods[node.func.attr].body,
                    removals_only=removals_only,
                    visited=visited | {node.func.attr},
                )
            ):
                return True
            if isinstance(node, ast.Delete) and any(
                _shared_root(function, target) for target in node.targets
            ):
                return True
            if (
                not removals_only
                and isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign))
                and any(
                    isinstance(target, (ast.Attribute, ast.Subscript))
                    and _shared_root(function, target)
                    for target in (
                        node.targets if isinstance(node, ast.Assign) else [node.target]
                    )
                )
            ):
                return True
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in (_REMOVERS if removals_only else _MUTATORS)
                and _shared_root(function, node.func.value)
            ):
                return True
    return False


def _yield_points(body: list[ast.stmt]) -> list[ast.AST]:
    return [
        node
        for statement in body
        for node in ast.walk(statement)
        if isinstance(node, (ast.Await, ast.AsyncFor, ast.AsyncWith))
    ]


def _later_statements(source: _Source, node: ast.AST, root: ast.stmt) -> list[ast.stmt]:
    """The statements that can still run inside `root` after `node` finishes.

    The statement that holds `node` counts, because `x = await f()` stores after
    the await. A block that ends in `return`, `raise`, `break` or `continue`
    leaves `root` there, so nothing after that block counts; a loop body can run
    again.
    """
    stmt = node
    while not isinstance(stmt, ast.stmt):
        stmt = source.parents[stmt]
    later: list[ast.stmt] = [stmt]
    while stmt is not root and stmt in source.parents:
        parent = source.parents[stmt]
        block = next(
            (
                found
                for field in ("body", "orelse", "finalbody")
                if isinstance(found := getattr(parent, field, None), list)
                and stmt in found
            ),
            None,
        )
        if block is not None:
            later += block[block.index(stmt) + 1 :]
            if isinstance(block[-1], (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                break
        if isinstance(parent, (ast.For, ast.AsyncFor, ast.While)):
            later += parent.body
        stmt = parent
    return later


def _awaits_mid_update(source: _Source, lock: ast.AsyncWith) -> bool:
    """True when the body reads `self` state, yields, and then changes state it can still reach."""
    for point in _yield_points(lock.body):
        read_before = any(
            isinstance(node, ast.Attribute)
            and isinstance(_root(node), ast.Name)
            and _root(node).id == "self"
            and (node.lineno, node.col_offset) < (point.lineno, point.col_offset)
            for statement in lock.body
            for node in ast.walk(statement)
        )
        if read_before and _state_changes(
            source, _later_statements(source, point, lock)
        ):
            return True
    return False


def _no_race_reason(
    source: _Source, lock: ast.With | ast.AsyncWith, held: str
) -> str | None:
    """Why removing `lock` leaves no race to find, or None when the body can race.

    An asyncio lock body switches tasks only at an `await`: with none between a
    read and its write the body is atomic already, unless another holder of the
    same lock awaits mid-update and this body takes an entry out under it. A
    threaded body races only when it changes shared state.
    """
    if isinstance(lock, ast.AsyncWith):
        if _awaits_mid_update(source, lock):
            return None
        others = [
            other
            for other in source.statements(ast.AsyncWith)
            if other is not lock
            and [ast.unparse(item.context_expr) for item in other.items] == [held]
        ]
        if any(
            _awaits_mid_update(source, other) for other in others
        ) and _state_changes(source, lock.body, removals_only=True):
            return None
        return (
            "no `await` sits between the body's read and its write and no other holder "
            "awaits mid-update under it, so the body cannot interleave and the lock removes no race"
        )
    if not _state_changes(source, lock.body):
        return "the guarded body changes no shared state, so removing the lock plants no race"
    return None


def _self_attribute(expr: ast.expr) -> str | None:
    """The attribute of `self` that `expr` reaches (`self.x[k].y` gives `x`), or None."""
    while isinstance(expr, (ast.Attribute, ast.Subscript)):
        inner = expr.value
        if isinstance(inner, ast.Name) and inner.id == "self":
            return expr.attr if isinstance(expr, ast.Attribute) else None
        expr = inner
    return None


def _changed_attributes(body: list[ast.stmt]) -> set[str]:
    """The attributes of `self` the statements store to, delete from or call a mutator on."""
    changed: set[str] = set()
    for statement in body:
        for node in ast.walk(statement):
            targets: list[ast.expr] = []
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
                targets = [node.target]
            elif isinstance(node, ast.Delete):
                targets = node.targets
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _MUTATORS
            ):
                targets = [node.func.value]
            changed.update(
                name for target in targets if (name := _self_attribute(target))
            )
    return changed


def _sole_user_reason(
    source: _Source, lock: ast.With | ast.AsyncWith, held: str
) -> str | None:
    """Why no other method shares what `lock` guards, or None when one does.

    One method that alone takes the lock and alone touches the attributes its body
    changes has no second thread to race against: a method of the same class
    other than `__init__` must take `held` or use one of those attributes. A body
    that changes state only through a helper changes no attribute here, so another
    method has to take the lock.
    """
    function = source.function_of(lock)
    owner = source.parents.get(function)
    changed = _changed_attributes(lock.body)
    if not isinstance(owner, ast.ClassDef):
        return None
    for method in owner.body:
        if (
            not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
            or method is function
            or method.name == "__init__"
        ):
            continue
        for node in ast.walk(method):
            takes_lock = isinstance(node, (ast.With, ast.AsyncWith)) and held in (
                ast.unparse(item.context_expr) for item in node.items
            )
            uses = bool(changed) and (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "self"
                and node.attr in changed
            )
            if takes_lock or uses:
                return None
    uses_clause = " or uses what its body changes" if changed else ""
    return (
        f"no other method of `{owner.name}` takes `{held}`{uses_clause}, "
        "so the one function that uses it has nothing to race"
    )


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
            anchors=(name,),
        )
        if reason := _sole_statement_reason(source.block_of(node), "wait"):
            site = _blocked(site, reason)
        elif _blocking_get_after(source, node):
            site = _blocked(
                site,
                "the function later blocks on a queue `.get()` per worker, so the wait "
                "is redundant and its removal changes nothing visible",
            )
        sites.append(site)
    return sites


def _blocking_get_after(source: _Source, node: ast.stmt) -> bool:
    """True when the function calls a bare `.get()` after `node`, which blocks until a worker puts.

    A `.get()` under an `if` that tests `.empty()` takes a value already queued, so it
    does not wait on a worker. `_under_emptiness_check` ignores the test's polarity and
    which queue it names, so any `.get()` under any `.empty()` test counts as non-blocking.
    """
    function = source.function_of(node)
    return function is not None and any(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "get"
        and not call.args
        and not call.keywords
        and call.lineno > node.end_lineno
        and not _under_emptiness_check(source, call)
        for call in ast.walk(function)
    )


def _under_emptiness_check(source: _Source, node: ast.AST) -> bool:
    """True when an enclosing `if` tests a `.empty()` call.

    The check ignores the test's polarity and which queue `.empty()` is called on, so
    it treats any `.get()` under an `if` that tests any `.empty()` as non-blocking.
    """
    while node in source.parents:
        node = source.parents[node]
        if isinstance(node, ast.If) and any(
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "empty"
            for call in ast.walk(node.test)
        ):
            return True
    return False


def _lock_pair(node: ast.stmt) -> tuple[ast.expr, ast.expr] | None:
    """The two lock expressions a `with` takes, nested or comma-separated, in order."""
    if not isinstance(node, (ast.With, ast.AsyncWith)):
        return None
    if len(node.items) == 2:
        pair = [item.context_expr for item in node.items]
    elif (
        len(node.items) == 1
        and len(node.body) == 1
        and isinstance(node.body[0], type(node))
    ):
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


def _rejects_unknown_key(test: ast.expr) -> bool:
    """True when `test` holds a `not in` check against a collection named like a record of past calls."""
    return any(
        isinstance(op, ast.NotIn) and _IDEMPOTENCY.search(ast.unparse(right))
        for compare in ast.walk(test)
        if isinstance(compare, ast.Compare)
        for op, right in zip(compare.ops, compare.comparators, strict=True)
    )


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
        block = source.block_of(node)
        if reason := _sole_statement_reason(block, "check"):
            site = _blocked(site, reason)
        elif not _has_side_effect(block[block.index(node) + 1 :]):
            site = _blocked(
                site,
                "nothing after the check changes state, so a repeat call does no harm",
            )
        elif _rejects_unknown_key(node.test):
            site = _blocked(
                site,
                "the guard rejects a key the code does not know, a state check and "
                "not a repeat call, so a duplicate-check label would misdescribe it",
            )
        sites.append(site)
    return sites


def _has_side_effect(statements: list[ast.stmt]) -> bool:
    """True when running `statements` twice could differ from running them once."""
    return any(
        isinstance(node, (ast.AugAssign, ast.Delete, ast.Await, ast.Yield))
        or (isinstance(node, ast.Call) and _callee(node) not in _PURE_CALLS)
        or (
            isinstance(node, (ast.Attribute, ast.Subscript))
            and isinstance(node.ctx, (ast.Store, ast.Del))
        )
        for stmt in statements
        for node in ast.walk(stmt)
    )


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
            f"`{item.optional_vars.id}` is opened without `with` in `{name}`, so it is closed only on garbage collection",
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
        quoted = f"{receiver}.{callee}" if callee in _HTTP_VERBS else callee
        site = Rewrite(
            timeout.lineno,
            start,
            end,
            "",
            f"the timeout is removed from the call to `{quoted}` in `{name}`",
            anchors=(name, quoted),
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
        held = _holder(source, node)
        site = Rewrite(
            bound.lineno,
            start,
            end,
            unbounded,
            f"`{_callee(node)}` loses its `{keyword}` bound in `{name}`",
            anchors=(name, (held or "").rsplit(".", 1)[-1]),
        )
        if _callee(node) == "lru_cache":
            site = _blocked(
                site, "ruff rewrites an unbounded `lru_cache` to `functools.cache`"
            )
        elif held and not _filled(source, held):
            site = _blocked(
                site,
                f"nothing adds to `{held}`, so removing its bound lets nothing grow",
            )
        sites.append(site)
    return sorted(sites, key=lambda site: site.start)


_FILLERS = {
    "add",
    "append",
    "appendleft",
    "extend",
    "extendleft",
    "insert",
    "put",
    "put_nowait",
    "setdefault",
    "update",
}


def _holder(source: _Source, call: ast.Call) -> str | None:
    """The `self.x` or name a collection is assigned to, or None when it is not assigned."""
    parent = source.parents.get(call)
    if isinstance(parent, ast.Assign) and len(parent.targets) == 1:
        return ast.unparse(parent.targets[0])
    if isinstance(parent, ast.AnnAssign) and parent.value is call:
        return ast.unparse(parent.target)
    return None


def _filled(source: _Source, held: str) -> bool:
    """True when the file adds to `held`: a filler call on it, an item store or an `+=`.

    A receiver counts by its last name, so `outbox.sent.append` fills `self.sent`.
    """
    name = held.rsplit(".", 1)[-1]

    def is_held(expr: ast.expr) -> bool:
        return ast.unparse(expr).rsplit(".", 1)[-1] == name

    for node in ast.walk(source.tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _FILLERS
            and is_held(node.func.value)
        ):
            return True
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.ctx, ast.Store)
            and is_held(node.value)
        ):
            return True
        if isinstance(node, ast.AugAssign) and is_held(node.target):
            return True
    return False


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
            anchors=(name, *_identifiers(node.test)),
        )
        if reason := _sole_statement_reason(source.block_of(node), "eviction"):
            site = _blocked(site, reason)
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
            closed = _closed_before(function, _names(assign.value, ast.Load), loop)
            if assign.lineno != assign.end_lineno:
                site = _blocked(site, "the query spans several lines")
            elif _names(assign.value, ast.Load) & rebound:
                site = _blocked(site, "the query depends on a name the loop rebinds")
            elif closed:
                site = _blocked(
                    site,
                    f"`{closed}` is bound by a `with` that does not enclose the loop, so the "
                    "moved query reads a closed resource and crashes",
                )
            sites.append(site)
    return sites


def _closed_before(function: ast.AST, names: set[str], loop: ast.stmt) -> str | None:
    """A name in `names` that a `with` binds and whose `with` does not enclose `loop`."""
    for node in ast.walk(function):
        if isinstance(node, (ast.With, ast.AsyncWith)) and not (
            node.lineno <= loop.lineno and loop.end_lineno <= node.end_lineno
        ):
            for item in node.items:
                if (
                    isinstance(item.optional_vars, ast.Name)
                    and item.optional_vars.id in names
                ):
                    return item.optional_vars.id
    return None


_CORRECTNESS = _contract(CORRECTNESS, "Detect")
_kind(
    DROP_GUARD,
    "guard",
    _sites(_raise_guards),
    _words(
        "guard, validation, precondition, reject, missing check, missing guard, unchecked, no longer raises"
    ),
    _CORRECTNESS + " Category 3, missing guard/validation branch.",
)
_kind(
    DROP_ASSIGNMENT,
    "assignment",
    _sites(_dropped_assignments),
    _words(
        "assign, stale, not updated, never updated, never set, no longer set, uninitializ, not initializ"
    ),
    _CORRECTNESS + " Category 1, missing/incomplete assignment.",
)
_kind(
    FSTRING_TO_LITERAL,
    "f-string",
    _sites(_interpolations),
    _words(
        "f-string, fstring, interpolat, placeholder, braces, f prefix, not substituted, unsubstituted"
    ),
    _CORRECTNESS + " Category 2, literal-vs-interpolation errors.",
)
_kind(
    INVERT_COMPARISON,
    "condition",
    _sites(_inverted_tests),
    _words(
        "invert, negat, polarity, opposite, backwards, reversed, flipped, wrong way round"
    ),
    _CORRECTNESS + " Category 5, inverted or incomplete conditionals.",
)
_CONCURRENCY = _contract(CONCURRENCY, "Detect")
_kind(
    DROP_LOCK,
    "lock",
    _sites(_lock_blocks),
    _words(
        "without the lock, unlocked, not locked, no lock, lock removed, removed the lock, lock is not held, race condition, data race, a race, can race, may race, race between, races with, lost update, lose updates, lost updates, thread-safe, thread safety, concurrent access, atomic, unsynchroniz, not synchroniz, unprotected, mutual exclusion, critical section"
    ),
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
    _words(
        "join, does not wait, doesn't wait, never waits, without waiting, not waited, still running, not finished, unfinished, orphan"
    ),
    _CONCURRENCY + " Async/concurrent task pitfalls, dangling async operations.",
)
_kind(
    SWAP_LOCK_ORDER,
    "lock pair",
    _sites(_lock_orders),
    _words(
        "deadlock, lock order, lock ordering, acquisition order, opposite order, reverse order, reversed order, inconsistent order, inconsistent lock, different order, circular wait"
    ),
    _CONCURRENCY + " Resource ordering, nested locks in inconsistent order.",
)
_kind(
    DROP_IDEMPOTENCY_GUARD,
    "duplicate check",
    _sites(_idempotency_guards),
    _words(
        "idempot, duplicate, dedup, replay, more than once, processed twice, handled twice, run twice, reprocess, re-process"
    ),
    _CONCURRENCY + " Idempotency, side effects in retry-able operations.",
)
_PERFORMANCE = _contract(PERFORMANCE, "Detect")
_kind(
    DROP_WITH_RESOURCE,
    "opened resource",
    _sites(_opened_resources),
    _words(
        "leak, context manager, never closed, not closed, unclosed, never close, left open, without closing, not released, no close, file descriptor, `with`, with statement, with block, try/finally"
    ),
    _PERFORMANCE + " Resource leaks, missing `with` for resource cleanup.",
)
_kind(
    DROP_TIMEOUT,
    "timed call",
    _sites(_timed_calls),
    _words("timeout, hang, indefinite, deadline, unbounded wait, no time limit"),
    _PERFORMANCE + " Timeouts and degradation, network calls without timeout.",
)
_kind(
    UNBOUND_COLLECTION,
    "bounded collection",
    _sites(_bounded_collections),
    _words(
        "unbounded, grows without, grow without, grow indefinitely, growing without, no bound, no size limit, maxsize, maxlen, evict, memory growth, memory leak, without a limit, no limit"
    ),
    _PERFORMANCE + " Unbounded growth, caches and queues without size limits.",
)
_kind(
    DROP_EVICT_GUARD,
    "eviction",
    _sites(_eviction_guards),
    _words(
        "evict, unbounded, grows without, grow without, grow indefinitely, no size limit, memory growth, memory leak, never trimmed, never pruned, never removed, without eviction"
    ),
    _PERFORMANCE + " Unbounded growth, caches without size limits or eviction.",
)
_kind(
    INLINE_HOISTED_QUERY,
    "loop read",
    _sites(_hoisted_queries),
    _words(
        "n+1, each iteration, every iteration, each pass, every pass, per iteration, per item, hoist, inside the loop, in the loop, within the loop, repeated query, repeated read, repeatedly"
    ),
    _PERFORMANCE + " N+1 patterns, database queries inside loops.",
)
_kind(SWAP_INDEPENDENT, "independent assignment pair", _sites(_swappable_pairs))
register_mutation(MutationKind(RENAME_LOCAL, "rename"))

CORRECTNESS_KINDS = (DROP_GUARD, DROP_ASSIGNMENT, FSTRING_TO_LITERAL, INVERT_COMPARISON)
CLEAN_KINDS = (SWAP_INDEPENDENT,)


_COMPARISON_CONTRACT = (
    _CORRECTNESS + " Category 4, boundary-condition / off-by-one omission."
)


def code_profile(
    stem: str,
    lens: str,
    path: str,
    source: str,
    renames: tuple[tuple[str, str, str], ...] = (),
) -> SeedProfile:
    """The profile of one clean seed: every kind its lens owns, plus the clean kinds."""
    targets: dict[str, tuple[Target, ...]] = {}
    if lens == CORRECTNESS:
        targets[LT_TO_LE] = lt_to_le_targets(
            path, source, provenance=_COMPARISON_CONTRACT
        )
        targets.update(boundary_targets(path, source, provenance=_COMPARISON_CONTRACT))
    for name in (*_LENS_KINDS.get(lens, ()), *CLEAN_KINDS):
        targets[name] = rewrite_targets(path, source, KINDS[name])
    targets[RENAME_LOCAL] = _rename_targets(path, source, renames)
    return SeedProfile(stem=stem, agent=lens, targets=targets, verdicts=(None, None))


def _rename_targets(
    path: str, source: str, renames: tuple[tuple[str, str, str], ...]
) -> tuple[Target, ...]:
    """One clean target per (function, old, new); a rename `RenameLocal` refuses is blocked."""
    if not renames:
        return (
            Target("no rename chosen", blocked="the seed names no local to rename"),
        )
    targets = []
    for function, old, new in renames:
        edit = RenameLocal(path, function, old, new)
        summary = f"the local `{old}` of `{function}` is renamed to `{new}`, behavior unchanged"
        try:
            edit.apply({path: source})
        except MutationError as error:
            targets.append(Target(summary, blocked=str(error)))
        else:
            targets.append(Target(summary, edits=(edit,)))
    return tuple(targets)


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
# locals a behavior-preserving derivative renames, as (function, old, new); a
# parameter, an f-string name or a taken new name is refused, which blocks the target.

_CORPUS: tuple[tuple[str, str, str, tuple[tuple[str, str, str], ...]], ...] = (
    ("lv-cr-billing", CORRECTNESS, "billing.py", (('line_total', 'total', 'amount'), ('invoice_total', 'total', 'subtotal'))),
    ("lv-cr-inventory", CORRECTNESS, "inventory.py", (('restock_plan', 'plan', 'orders'), ('reorder_list', 'skus', 'sku_list'))),
    ("lv-cr-scheduling", CORRECTNESS, "scheduling.py", (('next_open_start', 'candidate', 'window'), ('book', 'slots', 'room_slots'))),
    ("lv-cr-pagination", CORRECTNESS, "pagination.py", (('collect_pages', 'current', 'chunk'), ('page_links', 'links', 'nav'))),
    ("lv-cr-ratelimit", CORRECTNESS, "ratelimit.py", (('is_burst', 'recent', 'fresh'), ('remaining', 'used', 'consumed'))),
    ("lv-cr-shipping", CORRECTNESS, "shipping.py", (('weight_charge', 'extra_kg', 'further_kg'), ('total_shipping', 'total', 'subtotal'))),
    ("lv-cr-grading", CORRECTNESS, "grading.py", (('curve', 'curved', 'adjusted'), ('pass_rate', 'passed', 'passing'))),
    ("lv-cr-ledger", CORRECTNESS, "ledger.py", (('statement', 'rows', 'lines'), ('summary', 'text', 'message'))),
    ("lv-cc-metrics", CONCURRENCY, "metrics.py", (('sample_gauges', 'readers', 'samplers'), ('sample_gauges', 'reader', 'sampler'))),
    ("lv-cc-sessions", CONCURRENCY, "sessions.py", (('reap', 'dead', 'stale'), ('touch', 'entry', 'record'))),
    ("lv-cc-jobqueue", CONCURRENCY, "jobqueue.py", (('_work', 'skipped', 'was_cancelled'), ('_work', 'outcome', 'produced'))),
    ("lv-cc-transfers", CONCURRENCY, "transfers.py", (('move', 'low', 'lower_account'), ('run_transfers', 'workers', 'runners'))),
    ("lv-cc-loader", CONCURRENCY, "loader.py", (('warm', 'fetched', 'pulled'), ('invalidate', 'had', 'existed'))),
    ("lv-cc-booking", CONCURRENCY, "booking.py", (('sweep', 'stale', 'orphaned'), ('sweep', 'owner', 'holder'))),
    ("lv-cc-webhooks", CONCURRENCY, "webhooks.py", (('shutdown', 'pending', 'waiting'), ('receive_many', 'delivery_id', 'event_id'))),
    ("lv-cc-throttle", CONCURRENCY, "throttle.py", (('_refill', 'gained', 'refilled'), ('hammer', 'results', 'outcomes'))),
    ("lv-cc-spooler", CONCURRENCY, "spooler.py", (("cancel", "before", "queued_before"), ("print_all", "threads", "pool"))),
    ("lv-pf-catalog", PERFORMANCE, "catalog.py", (('upsert_products', 'chunk', 'piece'), ('price_changes', 'changed', 'updated'))),
    ("lv-pf-export", PERFORMANCE, "export.py", (('export_report', 'handle', 'stream'), ('export_report', 'writer', 'csv_writer'))),
    ("lv-pf-pricing", PERFORMANCE, "pricing.py", (('convert', 'converted', 'exchanged'), ('apply_discount', 'reduced', 'lowered'))),
    ("lv-pf-ingest", PERFORMANCE, "ingest.py", (('label_events', 'labelled', 'tagged'), ('ship', 'body', 'payload'))),
    ("lv-pf-assets", PERFORMANCE, "assets.py", (('save', 'handle', 'stream'), ('fetch', 'response', 'reply'))),
    ("lv-pf-directory", PERFORMANCE, "directory.py", (('load_users', 'teams', 'groups'), ('access_levels', 'admin_level', 'top_level'))),
    ("lv-pf-notify", PERFORMANCE, "notify.py", (('deliver_all', 'batch', 'drained'), ('post_webhook', 'body', 'encoded'))),
    ("lv-pf-rollup", PERFORMANCE, "rollup.py", (('rollup', 'totals', 'sums'), ('write_csv', 'writer', 'csv_writer'))),
    ("lv-pf-mirror", PERFORMANCE, "mirror.py", (('within_quota', 'fitting', 'allowed'), ('copy_all', 'total', 'copied_bytes'))),
)  # fmt: skip


def _register_corpus() -> None:
    fixtures = require_fixtures_dir()
    missing = [
        fixtures / stem / filename
        for stem, _, filename, _ in _CORPUS
        if not (fixtures / stem / filename).is_file()
    ]
    if missing:
        raise ValueError(
            "runtime._CORPUS names seed files that do not exist: "
            + ", ".join(str(path) for path in missing)
            + "; add the fixture or remove its row from the table"
        )
    for stem, lens, filename, renames in _CORPUS:
        source = (fixtures / stem / filename).read_text(encoding="utf-8")
        register_seed(code_profile(stem, lens, filename, source, renames))


_register_corpus()
