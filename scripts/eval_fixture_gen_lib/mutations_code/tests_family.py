"""Code-defect mutations and seed profiles for test-review and spec-compliance-review.

Each mutation kind has a site finder: a pure function of one Python file and the
seed's file tree that lists every place the kind can apply, in source order, each
as one text replacement (`Change`). The finder numbers sites for the CLI's
`--index`, builds the label, and marks a site `blocked` when its mutant would not
give one unambiguous finding. `SiteEdit` re-finds the sites when it applies, so a
seed that drifted fails loudly, and it splices through `splice_site`, which
requires one hunk, so a mutant differs from its seed by the planted defect alone.

A test-review defect is planted in the seed's test file; a spec-compliance defect
in its source file, and only where the spec's acceptance criteria tie the site to
exactly one criterion (`_tie`). `add-docstring`, plus the core `rename`, plant
nothing and derive a clean fixture.

`SEED_SPECS` lists the clean seeds in `evals/fixtures`; each is registered as a
profile when its directory exists.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..core import (
    MutationError,
    MutationKind,
    RenameIdentifier,
    SeedProfile,
    Target,
    load_tree,
    read_file,
    register_mutation,
    register_seed,
)
from ._edit import (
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
    COMPARISON_TOKENS,
    SourceIndex,
    comparison_operator_sites,
    names_around,
    parse_or_none,
    statement_blocks,
)

TEST_REVIEW = "test-review"
SPEC_COMPLIANCE = "spec-compliance-review"

FINDINGS_FIELD = "issues"


@dataclass(frozen=True)
class Change:
    """Replace `text[start:end]` with `replacement`; `blocked` says why the site cannot be used."""

    line: int
    start: int
    end: int
    replacement: str
    summary: str
    blocked: str | None = None
    # Names a report of this site quotes, such as the function; one that also
    # occurs elsewhere in the files, or is short, is dropped (see `near_names`).
    # `exact_names` are kept without that test: the changed constant, the subject
    # of a removed test, a removed function. The criterion the site is tied to
    # adds its wordings and its line in the spec.
    anchors: tuple[str, ...] = ()
    exact_names: tuple[str, ...] = ()
    criterion: int | None = None
    # Further `(file, seed line)` spots a correct report may point at.
    places: tuple[tuple, ...] = ()


Finder = Callable[[str, dict[str, str]], list[Change]]


@dataclass(frozen=True)
class Kind:
    """A mutation kind: where it applies, and the finding it plants (none when clean)."""

    name: str
    noun: str
    finder: Finder
    keywords: tuple[str, ...] = ()
    severities: tuple[str, ...] = ()
    provenance: str = ""

    @property
    def plants_finding(self) -> bool:
        return bool(self.keywords)


KINDS: dict[str, Kind] = {}


def declare(kind: Kind) -> Kind:
    register_mutation(MutationKind(kind.name, kind.noun))
    KINDS[kind.name] = kind
    return kind


@dataclass(frozen=True)
class SiteEdit:
    """Apply the `index`-th (1-based) site of `kind` in the file `path`.

        `line` and `text` are where that site was when the target was built. `tied` is
    the criterion the site breaks, as `_criteria` listed it then: a spec that has
    drifted would give the label the wrong criterion, so the edit refuses it.
    """

    path: str
    kind: str
    index: int
    line: int
    text: str
    tied: tuple[int, str, str, int] | None = None

    def apply(self, tree: dict[str, str]) -> None:
        if self.tied and self.tied not in _criteria(tree):
            raise MutationError(
                f"criterion {self.tied[0]} or its line in {self.tied[2]} differs from "
                f"the one `{self.kind}` was planned against"
            )
        seed_text = read_file(tree, self.path)
        tree[self.path] = splice_site(
            self.path,
            seed_text,
            KINDS[self.kind].finder(self.path, tree),
            self.index,
            f"{self.kind} needs site",
            expect=(self.line, self.text),
        )


def targets_for(kind: Kind, path: str, files: dict[str, str]) -> tuple[Target, ...]:
    """One target per site of `kind` in `path`; a seed with no site gets one blocked target."""
    changes = kind.finder(path, files)
    if not changes:
        return (no_site_target(kind.noun, path),)
    ids = finding_ids(kind.name, path, [change.line for change in changes])
    seed_text = files[path]
    return tuple(
        make_target(
            change.summary,
            (
                SiteEdit(
                    path,
                    kind.name,
                    index,
                    change.line,
                    seed_text[change.start : change.end],
                    _tied_criterion(files, change.criterion),
                ),
            ),
            blocked=change.blocked
            or mutant_hazard(
                seed_text, replace_site(seed_text, change, change.replacement)
            ),
            finding_id=finding_id if kind.plants_finding else None,
            keywords=kind.keywords,
            severities=kind.severities,
            fields=[FINDINGS_FIELD],
            provenance=kind.provenance,
            names=anchor_names(*change.anchors),
            exact_names=(
                *change.exact_names,
                *_criterion_wordings(change.criterion),
            ),
            places=(*change.places, *_criterion_places(files, change.criterion)),
        )
        for index, (change, finding_id) in enumerate(
            zip(changes, ids, strict=True), start=1
        )
    )


# --- reading the parse tree ---------------------------------------------------


@dataclass(frozen=True)
class Source:
    """A Python file's text, parse tree and offset index; `None` tree means it does not parse."""

    text: str
    tree: ast.Module | None
    index: SourceIndex

    @classmethod
    def read(cls, path: str, files: dict[str, str]) -> Source:
        text = read_file(files, path)
        return cls(text, parse_or_none(text), SourceIndex(text))

    def span(self, node: ast.AST) -> tuple[int, int]:
        return self.index.span(node)

    def segment(self, node: ast.AST) -> str:
        start, end = self.span(node)
        return self.text[start:end]

    def lines(self, first: int, last: int) -> tuple[int, int]:
        """The span of whole lines `first` to `last` (1-based), newline included."""
        return self.index.offset(first, 0), self.index.offset(last + 1, 0)

    def functions(self) -> list[ast.FunctionDef]:
        body = self.tree.body if self.tree else []
        return [node for node in body if isinstance(node, ast.FunctionDef)]

    def tests(self) -> list[ast.FunctionDef]:
        return [fn for fn in self.functions() if fn.name.startswith("test_")]


def _is_raises(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "raises"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "pytest"
    )


def _raises_calls(fn: ast.FunctionDef) -> list[ast.Call]:
    return [node for node in ast.walk(fn) if _is_raises(node)]


def _assert_count(fn: ast.FunctionDef) -> int:
    return sum(isinstance(node, ast.Assert) for node in ast.walk(fn))


def _contains_call(node: ast.AST) -> bool:
    return any(isinstance(inner, ast.Call) for inner in ast.walk(node))


def _is_docstring(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _first_line(fn: ast.FunctionDef) -> int:
    """The line of a function's first decorator, or of its `def`."""
    return min([fn.lineno, *(d.lineno for d in fn.decorator_list)])


def _equality(stmt: ast.Assert) -> ast.Compare | None:
    test = stmt.test
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        return test if isinstance(test.ops[0], ast.Eq) else None
    return None


def _module_files(files: dict[str, str]) -> dict[str, str]:
    """The Python files beside `path` that are not tests: the code under test."""
    return {
        name: text
        for name, text in files.items()
        if name.endswith(".py") and not name.rsplit("/", 1)[-1].startswith("test_")
    }


def _name_uses(tree: ast.AST, skip: ast.AST | None = None) -> Counter[str]:
    """How often each name is read, outside the `skip` subtree."""
    skipped = {id(node) for node in ast.walk(skip)} if skip else set()
    return Counter(
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and id(node) not in skipped
    )


def _orphaned_import(source: Source, removed: ast.AST) -> str | None:
    """An import that only the `removed` subtree uses, which removing it would leave unused."""
    if source.tree is None:
        return None
    before, after = _name_uses(source.tree), _name_uses(source.tree, removed)
    for node in source.tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            for alias in node.names:
                name = (alias.asname or alias.name).split(".")[0]
                if before[name] and not after[name]:
                    return f"removing it leaves the import of {name} unused"
    return None


def _delete_block(source: Source, first: int, last: int) -> tuple[int, int]:
    """The span to delete for lines `first` to `last` plus the blank run that would double.

    The blank lines after the block go with it; when the block ends the file, the
    blank lines before it go instead.
    """
    lines = source.index.lines
    while last < len(lines) and not lines[last].strip():
        last += 1
    if last >= len(lines):
        while first > 1 and not lines[first - 2].strip():
            first -= 1
    return source.index.offset(first, 0), source.index.offset(last + 1, 0)


# --- test-review: weaken or remove what a test checks -----------------------------


def _assertion_sites(source: Source) -> list[tuple[ast.FunctionDef, ast.Assert]]:
    return [
        (fn, stmt)
        for fn in source.tests()
        for stmt in fn.body
        if isinstance(stmt, ast.Assert)
    ]


def _not_sole_reason(fn: ast.FunctionDef) -> str | None:
    if _raises_calls(fn):
        return (
            "the test also checks through pytest.raises, so it still asserts something"
        )
    if _assert_count(fn) != 1:
        return (
            f"the test has {_assert_count(fn)} assertions, so the others still check it"
        )
    return None


def find_drop_assert(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn, stmt in _assertion_sites(source):
        summary = (
            f"the assertion of {fn.name} at line {stmt.lineno} removed, "
            "so the test asserts nothing"
        )
        blocked = _not_sole_reason(fn)
        compare = stmt.test if isinstance(stmt.test, ast.Compare) else None
        if compare is not None and isinstance(compare.left, ast.Call):
            start, end = source.span(stmt)
            new = source.segment(compare.left)
        else:
            start, end = source.lines(stmt.lineno, stmt.end_lineno)
            new = ""
            others = [s for s in fn.body if s is not stmt and not _is_docstring(s)]
            blocked = blocked or (
                None if others else "removing it would empty the test"
            )
        changes.append(
            Change(stmt.lineno, start, end, new, summary, blocked, (fn.name,))
        )
    return changes


def find_weaken_assert(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn, stmt in _assertion_sites(source):
        compare = _equality(stmt)
        summary = (
            f"the assertion of {fn.name} at line {stmt.lineno} weakened "
            "to `is not None`"
        )
        blocked = _not_sole_reason(fn) or (
            None
            if compare
            else "the assertion is not an equality, so it has no expected value to weaken"
        )
        start, end = source.span(stmt.test)
        new = f"{source.segment(compare.left)} is not None" if compare else ""
        changes.append(
            Change(stmt.lineno, start, end, new, summary, blocked, (fn.name,))
        )
    return changes


def _act_expression(
    source: Source, fn: ast.FunctionDef, stmt: ast.Assert, compare: ast.Compare
) -> str | None:
    """The code-under-test expression a tautology compares with itself."""
    left = compare.left
    if isinstance(left, ast.Constant):
        return None
    if not isinstance(left, ast.Name):
        return source.segment(left)
    for earlier in reversed(fn.body[: fn.body.index(stmt)]):
        if _stores(earlier, left.id):
            plain = isinstance(earlier, ast.Assign) and all(
                isinstance(target, ast.Name) for target in earlier.targets
            )
            if plain and _contains_call(earlier.value):
                return source.segment(earlier.value)
            return None
    return None


def _stores(stmt: ast.stmt, name: str) -> bool:
    """True when `stmt` binds the name `name`, by assignment, `+=`, a loop or a `with`."""
    return any(
        isinstance(node, ast.Name)
        and node.id == name
        and isinstance(node.ctx, ast.Store)
        for node in ast.walk(stmt)
    )


def find_tautology(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn, stmt in _assertion_sites(source):
        compare = _equality(stmt)
        summary = (
            f"the expected value of the assertion in {fn.name} at line {stmt.lineno} "
            "replaced by the computed value, so it compares a result with itself"
        )
        blocked = _not_sole_reason(fn)
        new = ""
        start = end = 0
        line = stmt.lineno
        if blocked is None and compare is None:
            blocked = "the assertion is not an equality, so it has no expected value"
        if blocked is None and compare is not None:
            right = compare.comparators[0]
            act = _act_expression(source, fn, stmt, compare)
            if _contains_call(right):
                blocked = "the expected value is already computed by a call"
            elif act is None:
                blocked = "the computed value cannot be read from the test"
            else:
                start, end = source.span(right)
                new = act
                line = source.index.line_of(start)
        changes.append(Change(line, start, end, new, summary, blocked, (fn.name,)))
    return changes


def _raise_match(call: ast.Call) -> str | None:
    for keyword in call.keywords:
        if (
            keyword.arg == "match"
            and isinstance(keyword.value, ast.Constant)
            and isinstance(keyword.value.value, str)
        ):
            return keyword.value.value
    return None


def _under_test(fn: ast.FunctionDef, files: dict[str, str]) -> list[str]:
    """The functions, methods and asserted attributes of the code under test that `fn` uses.

    A class is not the subject: its name is the word of every test of it.
    """
    trees = [
        tree
        for text in _module_files(files).values()
        if (tree := parse_or_none(text)) is not None
    ]
    functions = {
        node.name
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
    }
    attributes = {
        node.attr
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
    }
    called = [
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(fn)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name | ast.Attribute)
    ]
    asserted = [
        node.attr
        for stmt in ast.walk(fn)
        if isinstance(stmt, ast.Assert)
        for node in ast.walk(stmt)
        if isinstance(node, ast.Attribute)
    ]
    return list(
        dict.fromkeys(
            [
                *(name for name in called if name in functions),
                *(name for name in asserted if name in attributes | functions),
            ]
        )
    )


def _literal(pattern: str | None) -> tuple[str, ...]:
    """The pattern when it is plain words, such as an error message a report can quote."""
    return (pattern,) if pattern and re.fullmatch(r"[\w ,.'-]+", pattern) else ()


def _raise_places(
    files: dict[str, str], match: str | None
) -> tuple[tuple[str, int], ...]:
    """Where the code under test raises the error a removed test matched, as (file, line)."""
    if match is None:
        return ()
    return tuple(
        (name, text.count("\n", 0, found.start()) + 1)
        for name, text in sorted(_module_files(files).items())
        for found in re.finditer(match, text)
    )


def find_drop_error_test(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    modules = "\n".join(_module_files(files).values())
    tests = source.tests()
    changes = []
    for fn in tests:
        calls = _raises_calls(fn)
        if not calls:
            continue
        match = _raise_match(calls[0])
        sharing = [
            other.name
            for other in tests
            if other is not fn
            and any(_raise_match(call) == match for call in _raises_calls(other))
        ]
        blocked = None
        if match is None:
            blocked = (
                "the test names no `match`, so no one raise site can be tied to it"
            )
        elif len(re.findall(match, modules)) != 1:
            blocked = (
                f"the pattern {match!r} does not identify one raise site in the module"
            )
        elif sharing:
            blocked = f"{sharing[0]} checks the same error"
        blocked = blocked or _orphaned_import(source, fn)
        first = _first_line(fn)
        start, end = _delete_block(source, first, fn.end_lineno)
        summary = f"the error-path test {fn.name} removed, leaving that error unchecked"
        changes.append(
            Change(
                first,
                start,
                end,
                "",
                summary,
                blocked,
                _literal(match),
                exact_names=tuple(_under_test(fn, files)),
                places=_raise_places(files, match),
            )
        )
    return changes


EDGE_WORDS = frozenset(
    {"empty", "boundary", "zero", "exactly", "limit", "minimum", "maximum"}
)


def _boundaries(fn: ast.FunctionDef, constants: dict[str, int]) -> set[str]:
    """The limits a test pins exactly: each constant it names and each literal equal to one, by value.

    A constant counts by its value, so `clamp(3)` and `clamp(LIMIT)` pin the
    same boundary when `LIMIT` is 3. A literal under 2 is too common to count,
    and a value in arithmetic (`LIMIT + 1`) is next to the boundary, not on it.
    The count of a repetition (`"x" * LIMIT`, `[0] * LIMIT`) is the boundary itself.
    """
    values = set(constants.values())
    beside = {
        id(operand)
        for node in ast.walk(fn)
        if isinstance(node, ast.BinOp) and not _repeats(node)
        for operand in (node.left, node.right)
    }
    found = set()
    for node in ast.walk(fn):
        if id(node) in beside:
            continue
        if isinstance(node, ast.Name) and node.id in constants:
            found.add(str(constants[node.id]))
        elif _is_int(node) and node.value >= 2 and node.value in values:
            found.add(str(node.value))
    return found


def _repeats(node: ast.BinOp) -> bool:
    """True for `<string or list literal> * n` and `n * <string or list literal>`."""
    return isinstance(node.op, ast.Mult) and any(
        isinstance(operand, ast.List)
        or (isinstance(operand, ast.Constant) and isinstance(operand.value, str))
        for operand in (node.left, node.right)
    )


def _module_limits(files: dict[str, str]) -> dict[str, int]:
    """The integer constants of the code under test, by name."""
    limits: dict[str, int] = {}
    for text in _module_files(files).values():
        limits.update(
            _module_constants(Source(text, parse_or_none(text), SourceIndex(text)))
        )
    return limits


def find_drop_edge_test(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    tests = source.tests()
    limits = _module_limits(files)
    changes = []
    for fn in tests:
        edge = EDGE_WORDS & set(fn.name.split("_"))
        if not edge or _raises_calls(fn):
            continue
        sharing = [
            other.name
            for other in tests
            if other is not fn and edge & set(other.name.split("_"))
        ]
        pinned = _boundaries(fn, limits)
        rechecking = [
            (other.name, min(shared))
            for other in tests
            if other is not fn and (shared := pinned & _boundaries(other, limits))
        ]
        blocked = (
            (f"{sharing[0]} names the same edge" if sharing else None)
            or (
                f"{rechecking[0][0]} also checks the boundary {rechecking[0][1]}"
                if rechecking
                else None
            )
            or _orphaned_import(source, fn)
        )
        first = _first_line(fn)
        start, end = _delete_block(source, first, fn.end_lineno)
        summary = f"the edge-case test {fn.name} removed, leaving that edge unchecked"
        subject = tuple(_under_test(fn, files))
        changes.append(
            Change(first, start, end, "", summary, blocked, exact_names=subject)
        )
    return changes


def find_broaden_raises(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn in source.tests():
        for call in _raises_calls(fn):
            blocked = None
            caught = next(
                (
                    item.optional_vars
                    for node in ast.walk(fn)
                    if isinstance(node, ast.With)
                    for item in node.items
                    if item.context_expr is call and item.optional_vars
                ),
                None,
            )
            if caught is not None:
                blocked = "the test inspects the caught error, so it stays specific"
            start, end = source.span(call)
            summary = (
                f"the pytest.raises of {fn.name} at line {call.lineno} broadened "
                "to catch any Exception"
            )
            changes.append(
                Change(
                    call.lineno,
                    start,
                    end,
                    "pytest.raises(Exception)",
                    summary,
                    blocked,
                    (fn.name,),
                )
            )
    return changes


def find_vague_test_name(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for ordinal, fn in enumerate(source.tests(), start=1):
        start = source.index.offset(fn.lineno, fn.col_offset + len("def "))
        end = start + len(fn.name)
        blocked = None
        if (
            source.text[start:end] != fn.name
            or len(re.findall(rf"\b{fn.name}\b", source.text)) != 1
        ):
            blocked = (
                "the test name is used somewhere else, so renaming it changes more"
            )
        new = f"test_case_{ordinal}"
        summary = f"the test {fn.name} renamed to {new}, which says nothing about its behavior"
        changes.append(Change(fn.lineno, start, end, new, summary, blocked, (new,)))
    return changes


def humanize(name: str) -> str:
    words = name.removeprefix("test_").replace("_", " ").strip()
    return words[:1].upper() + words[1:] + "."


def find_add_docstring(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn in source.functions():
        first = fn.body[0]
        if _is_docstring(first) or first.lineno == fn.lineno:
            continue
        indent = " " * first.col_offset
        decorators = getattr(first, "decorator_list", ())
        top = min([first.lineno, *(d.lineno for d in decorators)])
        at = source.index.offset(top, 0)
        summary = f"a one-line docstring added to {fn.name}, behavior unchanged"
        new = f'{indent}"""{humanize(fn.name)}"""\n'
        changes.append(Change(top, at, at, new, summary))
    return changes


_TEST_REVIEW_CONTRACT = "plugins/dev-team/agents/test-review.md"

ASSERT_KEYWORDS = (
    "no assertion",
    "no assert",
    "asserts nothing",
    "without an assertion",
    "does not assert",
    "doesn't assert",
    "never asserts",
    "missing assertion",
    "nothing is asserted",
    "verifies nothing",
    "checks nothing",
)
DROP_ASSERT = declare(
    Kind(
        "drop-assert",
        "assertion",
        find_drop_assert,
        ASSERT_KEYWORDS,
        ("error", "warning"),
        f"Contract: {_TEST_REVIEW_CONTRACT} § Detect (Assertion quality: tests with no assertion) "
        "and Severity Anchors (no assertion is an error).",
    )
)
WEAKEN_ASSERT = declare(
    Kind(
        "weaken-assert",
        "assertion",
        find_weaken_assert,
        (
            "is not None",
            "not none",
            "non-specific",
            "nonspecific",
            "weak",
            "truthiness",
            "specific value",
            "any value",
            "does not check the value",
            "doesn't check the value",
        ),
        ("error", "warning"),
        f"Contract: {_TEST_REVIEW_CONTRACT} § Detect (Assertion quality: non-specific "
        "assertions) and Severity Anchors (a truthiness-only check is an error).",
    )
)
TAUTOLOGY = declare(
    Kind(
        "tautology",
        "assertion",
        find_tautology,
        (
            "tautolog",
            "circular",
            "to itself",
            "against itself",
            "same expression",
            "always pass",
            "always true",
            "derived from the code under test",
            "computed value as the expected",
        ),
        ("error", "warning"),
        f"Contract: {_TEST_REVIEW_CONTRACT} § Detect (Oracle provenance: a circular "
        "oracle derives its expected value from the code under test).",
    )
)
# A missing test is reported by what it left unchecked, so each kind names its own
# subject and no word is shared: a report of one kind never satisfies the other's label.
DROP_ERROR_TEST = declare(
    Kind(
        "drop-error-test",
        "error-path test",
        find_drop_error_test,
        (
            "error path",
            "error case",
            "error handling",
            "exception",
            "invalid input",
            "failure path",
            "raises",
        ),
        ("error", "warning"),
        f"Contract: {_TEST_REVIEW_CONTRACT} § Detect (Coverage gaps: missing error paths).",
    )
)
DROP_EDGE_TEST = declare(
    Kind(
        "drop-edge-test",
        "edge-case test",
        find_drop_edge_test,
        (
            "edge case",
            "edge-case",
            "boundary",
            "empty input",
            "empty case",
            "at the limit",
        ),
        ("error", "warning"),
        f"Contract: {_TEST_REVIEW_CONTRACT} § Detect (Coverage gaps: missing edge cases).",
    )
)
BROADEN_RAISES = declare(
    Kind(
        "broaden-raises",
        "pytest.raises",
        find_broaden_raises,
        (
            "raises(Exception)",
            "any exception",
            "bare exception",
            "broad exception",
            "generic exception",
            "base exception",
            "too broad",
            "too general",
            "overly broad",
            "any error",
        ),
        ("error", "warning"),
        f"Contract: {_TEST_REVIEW_CONTRACT} § Detect (Assertion quality: non-specific assertions).",
    )
)
VAGUE_TEST_NAME = declare(
    Kind(
        "vague-test-name",
        "test",
        find_vague_test_name,
        (
            "descriptive",
            "rename",
            "vague",
            "meaningless",
            "says nothing",
            "uninformative",
            "does not describe",
            "doesn't describe",
            "misleading name",
            "unclear name",
            "test name",
        ),
        ("suggestion", "warning"),
        f"Contract: {_TEST_REVIEW_CONTRACT} § Detect (Test hygiene: misleading test "
        "descriptions) and Severity Anchors (a name that reveals nothing is a suggestion).",
    )
)
ADD_DOCSTRING = declare(Kind("add-docstring", "function", find_add_docstring))


# --- spec-compliance-review: make one acceptance criterion unmet -------------------


def _criteria(files: dict[str, str]) -> list[tuple[int, str, str, int]]:
    """The numbered acceptance criteria of the seed's spec: (number, text, file, line)."""
    for path, text in sorted(files.items()):
        if path.startswith("docs/") and path.endswith(".md"):
            section = re.search(
                r"^## Acceptance criteria\n(.*?)(?=^## |\Z)",
                text,
                re.DOTALL | re.MULTILINE,
            )
            if section:
                return [
                    (
                        int(found.group(1)),
                        found.group(2),
                        path,
                        text.count("\n", 0, section.start(1) + found.start()) + 1,
                    )
                    for found in re.finditer(
                        r"^(\d+)\.\s+(.*)$", section.group(1), re.MULTILINE
                    )
                ]
    return []


def spec_criteria(files: dict[str, str]) -> list[tuple[int, str]]:
    """The numbered acceptance criteria of the seed's spec, as (number, text)."""
    return [(number, text) for number, text, _, _ in _criteria(files)]


def _tied_criterion(
    files: dict[str, str], number: int | None
) -> tuple[int, str, str, int] | None:
    return next((c for c in _criteria(files) if c[0] == number), None)


def _criterion_wordings(number: int | None) -> tuple[str, ...]:
    """How a report names criterion `number`; each is looked for as a whole phrase."""
    if number is None:
        return ()
    return (
        f"criterion {number}",
        f"criterion #{number}",
        f"AC{number}",
        f"AC-{number}",
    )


# Criteria sit on adjacent spec lines, so a window around one would reach the next.
CRITERION_LINE_WINDOW = 0


def _criterion_places(
    files: dict[str, str], number: int | None
) -> tuple[tuple[str, int, int], ...]:
    """The spec line of criterion `number`, which a report of its breach may cite."""
    return tuple(
        (path, line, CRITERION_LINE_WINDOW)
        for found, _, path, line in _criteria(files)
        if found == number
    )


def _number(value: int) -> str:
    return rf"(?<![\d.]){value}(?!\d)"


def _tie(files: dict[str, str], *patterns: str) -> tuple[int | None, str | None]:
    """The one criterion every pattern matches, or why the site maps to no one criterion."""
    hits = [
        number
        for number, text in spec_criteria(files)
        if all(re.search(pattern, text) for pattern in patterns)
    ]
    if len(hits) == 1:
        return hits[0], None
    return (
        None,
        f"{len(hits)} acceptance criteria name it, not one, so the defect has no one criterion",
    )


def _constant_assignments(source: Source) -> list[ast.Assign]:
    """The module-level `NAME = <int>` assignments, in the order defined."""
    return [
        node
        for node in (source.tree.body if source.tree else [])
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and re.fullmatch(r"[A-Z][A-Z0-9_]*", node.targets[0].id)
        and _is_int(node.value)
    ]


def _module_constants(source: Source) -> dict[str, int]:
    return {
        node.targets[0].id: node.value.value for node in _constant_assignments(source)
    }


def _is_int(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int


def find_change_limit(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for node in _constant_assignments(source):
        name, old = node.targets[0].id, node.value.value
        criterion, blocked = _tie(files, _number(old))
        start, end = source.span(node.value)
        summary = f"the limit {name} changed from {old} to {old + 1}" + (
            f", so criterion {criterion} is no longer met" if criterion else ""
        )
        changes.append(
            Change(
                node.lineno,
                start,
                end,
                str(old + 1),
                summary,
                blocked,
                exact_names=(name,),
                criterion=criterion,
            )
        )
    return changes


_FLIPPED = {ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">"}


def _limit_value(node: ast.AST, constants: dict[str, int]) -> int | None:
    if _is_int(node):
        return node.value
    return constants.get(node.id) if isinstance(node, ast.Name) else None


def find_flip_boundary(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    constants = _module_constants(source)
    compares = [
        node
        for node in ast.walk(source.tree or ast.Module([], []))
        if isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and type(node.ops[0]) in _FLIPPED
    ]
    token_sites = {op: comparison_operator_sites(source.text, op) for op in _FLIPPED}
    changes = []
    for node in sorted(compares, key=lambda n: (n.lineno, n.col_offset)):
        limits = [
            value
            for value in (
                _limit_value(node.left, constants),
                _limit_value(node.comparators[0], constants),
            )
            if value is not None and value >= 2
        ]
        if len(limits) != 1:
            continue
        op = type(node.ops[0])
        gap_start = source.span(node.left)[1]
        gap_end = source.span(node.comparators[0])[0]
        site = next(
            (s for s in token_sites[op] if gap_start <= s.start < gap_end), None
        )
        if site is None:
            continue
        at = site.start
        line = source.index.line_of(at)
        token = COMPARISON_TOKENS[op]
        limit = [
            operand.id
            for operand in (node.left, node.comparators[0])
            if isinstance(operand, ast.Name) and operand.id in constants
        ]
        criterion, blocked = _tie(files, _number(limits[0]))
        summary = (
            f"the comparison `{token}` at line {line} becomes "
            f"`{_FLIPPED[op]}`, so the boundary of criterion {criterion} moves by one"
            if criterion
            else f"the comparison `{token}` at line {line} becomes `{_FLIPPED[op]}`"
        )
        changes.append(
            Change(
                line,
                at,
                at + len(token),
                _FLIPPED[op],
                summary,
                blocked,
                tuple(names_around(source.text, at)),
                exact_names=tuple(limit),
                criterion=criterion,
            )
        )
    return changes


def _strings(node: ast.AST) -> list[str]:
    """The string literals in `node`, dictionary keys excluded."""
    keys = {
        id(key)
        for inner in ast.walk(node)
        if isinstance(inner, ast.Dict)
        for key in inner.keys
    }
    return [
        inner.value
        for inner in ast.walk(node)
        if isinstance(inner, ast.Constant)
        and isinstance(inner.value, str)
        and id(inner) not in keys
    ]


def _status_of(stmt: ast.Return) -> ast.Constant | None:
    value = stmt.value
    if isinstance(value, ast.Tuple) and value.elts and _is_status(value.elts[0]):
        return value.elts[0]
    return None


def _is_status(node: ast.AST) -> bool:
    return _is_int(node) and 100 <= node.value <= 599


def _return_tie(
    files: dict[str, str], stmt: ast.Return, status: int
) -> tuple[int | None, str | None]:
    return _tie(files, _number(status), *(re.escape(text) for text in _strings(stmt)))


def _callables(source: Source) -> list[ast.FunctionDef]:
    """Every function and method of the module, in source order."""
    found = [
        node
        for node in ast.walk(source.tree or ast.Module([], []))
        if isinstance(node, ast.FunctionDef)
    ]
    return sorted(found, key=lambda node: node.lineno)


def find_drop_validation(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    guards = [
        (fn, block, stmt)
        for fn in _callables(source)
        for block in statement_blocks(fn)
        for stmt in block
        if isinstance(stmt, ast.If)
        and not stmt.orelse
        and len(stmt.body) == 1
        and isinstance(stmt.body[0], ast.Raise | ast.Return)
    ]
    for fn, block, stmt in sorted(guards, key=lambda found: found[2].lineno):
        inner = stmt.body[0]
        criterion, blocked = None, None
        if isinstance(inner, ast.Raise):
            messages = _strings(inner)
            if not messages:
                blocked = "the raise carries no message the spec names"
            else:
                criterion, blocked = _tie(files, re.escape(messages[0]))
        else:
            status = _status_of(inner)
            if status is None:
                continue
            criterion, blocked = _return_tie(files, inner, status.value)
        blocked = blocked or (
            "the guard is the only statement of its block" if len(block) == 1 else None
        )
        start, end = source.lines(stmt.lineno, stmt.end_lineno)
        summary = (
            f"the guard at line {stmt.lineno} of {fn.name} removed, so criterion "
            f"{criterion} is no longer enforced"
            if criterion
            else f"the guard at line {stmt.lineno} of {fn.name} removed"
        )
        changes.append(
            Change(
                stmt.lineno,
                start,
                end,
                "",
                summary,
                blocked,
                (fn.name,),
                criterion=criterion,
            )
        )
    return changes


def _other_status(code: int) -> int:
    if code == 200:
        return 201
    if code // 100 == 2:
        return 200
    if code == 400:
        return 422
    if code // 100 == 4:
        return 400
    return 500 if code != 500 else 503


def _status_constants(stmt: ast.Return) -> list[ast.Constant]:
    found = []
    if (status := _status_of(stmt)) is not None:
        found.append(status)
    for node in ast.walk(stmt):
        if isinstance(node, ast.Dict):
            found.extend(
                value
                for key, value in zip(node.keys, node.values, strict=True)
                if isinstance(key, ast.Constant)
                and key.value in ("status", "status_code")
                and _is_status(value)
            )
        if isinstance(node, ast.Call):
            found.extend(
                keyword.value
                for keyword in node.keywords
                if keyword.arg in ("status", "status_code")
                and _is_status(keyword.value)
            )
    return found


def find_wrong_status(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    returns = sorted(
        (
            node
            for node in ast.walk(source.tree or ast.Module([], []))
            if isinstance(node, ast.Return)
        ),
        key=lambda node: node.lineno,
    )
    changes = []
    for stmt in returns:
        for constant in _status_constants(stmt):
            old = constant.value
            criterion, blocked = _return_tie(files, stmt, old)
            start, end = source.span(constant)
            summary = (
                f"the status {old} at line {constant.lineno} changed to {_other_status(old)}, "
                f"so criterion {criterion} is no longer met"
                if criterion
                else f"the status {old} at line {constant.lineno} changed to {_other_status(old)}"
            )
            changes.append(
                Change(
                    constant.lineno,
                    start,
                    end,
                    str(_other_status(old)),
                    summary,
                    blocked,
                    tuple(names_around(source.text, start)),
                    criterion=criterion,
                )
            )
    return changes


def _uses_of(name: str, files: dict[str, str]) -> int:
    count = 0
    for text in files.values():
        if (tree := parse_or_none(text)) is None:
            continue
        count += sum(
            (isinstance(node, ast.Name) and node.id == name)
            or (isinstance(node, ast.Attribute) and node.attr == name)
            for node in ast.walk(tree)
        )
    return count


def find_delete_function(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    modules = _module_files(files)
    members = [(fn, None) for fn in source.functions()] + [
        (fn, cls)
        for cls in (source.tree.body if source.tree else [])
        if isinstance(cls, ast.ClassDef)
        for fn in cls.body
        if isinstance(fn, ast.FunctionDef)
    ]
    changes = []
    for fn, cls in sorted(members, key=lambda pair: pair[0].lineno):
        if fn.name.startswith("_"):
            continue
        criterion, blocked = _tie(files, rf"`{re.escape(fn.name)}\b")
        if _uses_of(fn.name, modules):
            blocked = "other code calls it, so removing it breaks the module, not one criterion"
        elif cls is not None and not [
            m for m in cls.body if m is not fn and not _is_docstring(m)
        ]:
            blocked = "it is the only member of its class"
        first = _first_line(fn)
        start, end = _delete_block(source, first, fn.end_lineno)
        summary = (
            f"the function {fn.name} removed, so criterion {criterion} is no longer met"
            if criterion
            else f"the function {fn.name} removed"
        )
        changes.append(
            Change(
                first,
                start,
                end,
                "",
                summary,
                blocked,
                exact_names=(fn.name,),
                criterion=criterion,
            )
        )
    return changes


_SPEC_CONTRACT = "plugins/dev-team/agents/spec-compliance-review.md"
_UNMET = (
    "criteri",
    "unmet",
    "not met",
    "no longer met",
    "no longer satisfied",
    "no longer enforced",
    "acceptance",
    "specification",
    "requirement",
    "does not meet",
)
_UNMET_PROVENANCE = (
    f"Contract: {_SPEC_CONTRACT} § Detection Patterns (Unmet acceptance criteria) "
    "and Severity Rules (an unmet criterion is always an error)."
)
CHANGE_LIMIT = declare(
    Kind(
        "change-limit",
        "limit",
        find_change_limit,
        (*_UNMET, "threshold", "limit constant"),
        ("error",),
        _UNMET_PROVENANCE,
    )
)
FLIP_BOUNDARY = declare(
    Kind(
        "flip-boundary",
        "boundary",
        find_flip_boundary,
        (*_UNMET, "boundary", "off-by-one", "inclusive", "exclusive"),
        ("error",),
        _UNMET_PROVENANCE,
    )
)
DROP_VALIDATION = declare(
    Kind(
        "drop-validation",
        "validation",
        find_drop_validation,
        (
            *_UNMET,
            "validation",
            "guard",
            "no longer rejects",
            "no longer raises",
            "not validated",
            "unvalidated",
        ),
        ("error",),
        _UNMET_PROVENANCE,
    )
)
WRONG_STATUS = declare(
    Kind(
        "wrong-status",
        "status code",
        find_wrong_status,
        (*_UNMET, "status code", "http status", "wrong status"),
        ("error",),
        _UNMET_PROVENANCE,
    )
)
DELETE_FUNCTION = declare(
    Kind(
        "delete-function",
        "function",
        find_delete_function,
        (
            *_UNMET,
            "not implemented",
            "no implementation",
            "is missing",
            "removed",
            "no longer exists",
        ),
        ("error",),
        _UNMET_PROVENANCE,
    )
)

# --- seed profiles ------------------------------------------------------------


@dataclass(frozen=True)
class SeedSpec:
    """A clean seed in `evals/fixtures`: its lens, the file defects go in, and its rename."""

    stem: str
    lens: str
    path: str
    rename: tuple[str, str]


KINDS_BY_LENS: dict[str, tuple[Kind, ...]] = {
    TEST_REVIEW: (
        DROP_ASSERT,
        WEAKEN_ASSERT,
        TAUTOLOGY,
        DROP_ERROR_TEST,
        DROP_EDGE_TEST,
        BROADEN_RAISES,
        VAGUE_TEST_NAME,
        ADD_DOCSTRING,
    ),
    SPEC_COMPLIANCE: (
        CHANGE_LIMIT,
        FLIP_BOUNDARY,
        DROP_VALIDATION,
        WRONG_STATUS,
        DELETE_FUNCTION,
        ADD_DOCSTRING,
    ),
}

SEED_SPECS = (
    SeedSpec(
        "lv-tr-shopping-cart",
        TEST_REVIEW,
        "test_cart.py",
        ("MAX_LINE_QUANTITY", "LINE_QUANTITY_CAP"),
    ),
    SeedSpec(
        "lv-tr-text-slugs",
        TEST_REVIEW,
        "test_textkit.py",
        ("MAX_SLUG_LENGTH", "SLUG_LENGTH_LIMIT"),
    ),
    SeedSpec(
        "lv-tr-unit-conversion",
        TEST_REVIEW,
        "test_unit_convert.py",
        ("ABSOLUTE_ZERO_C", "COLDEST_CELSIUS"),
    ),
    SeedSpec(
        "lv-tr-roman-numerals",
        TEST_REVIEW,
        "test_roman.py",
        ("MAX_ROMAN_VALUE", "LARGEST_NUMERAL"),
    ),
    SeedSpec(
        "lv-tr-date-ranges",
        TEST_REVIEW,
        "test_ranges.py",
        ("DAYS_PER_WEEK", "WEEK_LENGTH_DAYS"),
    ),
    SeedSpec(
        "lv-tr-inventory",
        TEST_REVIEW,
        "test_inventory.py",
        ("LOW_STOCK_THRESHOLD", "REORDER_LEVEL"),
    ),
    SeedSpec(
        "lv-tr-pair-parser",
        TEST_REVIEW,
        "test_kvparse.py",
        ("MAX_PAIRS", "PAIR_COUNT_LIMIT"),
    ),
    SeedSpec(
        "lv-tr-bank-account",
        TEST_REVIEW,
        "test_account.py",
        ("OVERDRAFT_LIMIT_CENTS", "OVERDRAFT_ALLOWANCE_CENTS"),
    ),
    SeedSpec(
        "lv-sc-password-policy",
        SPEC_COMPLIANCE,
        "src/password_policy.py",
        ("MIN_LENGTH", "MINIMUM_LENGTH"),
    ),
    SeedSpec(
        "lv-sc-rate-limiter",
        SPEC_COMPLIANCE,
        "src/rate_limiter.py",
        ("REQUEST_LIMIT", "REQUESTS_PER_WINDOW"),
    ),
    SeedSpec(
        "lv-sc-loan-desk",
        SPEC_COMPLIANCE,
        "src/loan_desk.py",
        ("LOAN_DAYS", "LOAN_PERIOD_DAYS"),
    ),
    SeedSpec(
        "lv-sc-booking-api",
        SPEC_COMPLIANCE,
        "src/booking_api.py",
        ("MAX_PARTY_SIZE", "PARTY_SIZE_LIMIT"),
    ),
    SeedSpec(
        "lv-sc-coupon-redemption",
        SPEC_COMPLIANCE,
        "src/coupon_redemption.py",
        ("VALID_DAYS", "VALIDITY_DAYS"),
    ),
    SeedSpec(
        "lv-sc-upload-validator",
        SPEC_COMPLIANCE,
        "src/upload_validator.py",
        ("MAX_FILES", "FILES_PER_REQUEST"),
    ),
    SeedSpec(
        "lv-sc-shipping-fee",
        SPEC_COMPLIANCE,
        "src/shipping_fee.py",
        ("FLAT_FEE_CENTS", "STANDARD_FEE_CENTS"),
    ),
    SeedSpec(
        "lv-sc-streak-tracker",
        SPEC_COMPLIANCE,
        "src/streak_tracker.py",
        ("GOLD_DAYS", "TOP_BADGE_DAYS"),
    ),
)


def profile_for(spec: SeedSpec, fixtures_dir: Path) -> SeedProfile:
    files = load_tree(fixtures_dir / spec.stem)
    targets = {
        kind.name: targets_for(kind, spec.path, files)
        for kind in KINDS_BY_LENS[spec.lens]
    }
    targets["rename"] = (
        Target(
            f"the constant {spec.rename[0]} renamed to {spec.rename[1]}, behavior unchanged",
            edits=(RenameIdentifier(*spec.rename),),
        ),
    )
    verdicts = ("pass", None) if spec.lens == TEST_REVIEW else ("pass", "fail")
    return SeedProfile(spec.stem, spec.lens, targets, verdicts=verdicts)


for _spec in SEED_SPECS:
    if (require_fixtures_dir() / _spec.stem).is_dir():
        register_seed(profile_for(_spec, require_fixtures_dir()))
