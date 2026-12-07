#!/usr/bin/env python3
"""test_audit.py: classify tests by the shape of their asserts.

A prose pin is a test whose every assert is a presence check on text read
from a markdown file. A trivial-assert test has only `callable(x)`,
`isinstance(x, T)`, or `x is not None` asserts. A test that calls
`pytest.raises` or an `assert_*` / `mock.assert_*` helper is never a prose pin
or a trivial-assert test, whatever its plain asserts check; the one exception
is a prose check, below. Every other test has the shape "behavior".
Precedence: prose-pin > trivial-assert > behavior.

Text derivation. A call on markdown text yields text only when it preserves
text; a validator, linter or code-under-test call yields something else.
  - A name is text, a match, a list, a path or a compiled pattern only when
    every binding of it in scope derives that kind. An assignment, `for`,
    walrus, `with ... as`, `except ... as` or parameter that does not derive it
    drops the name, and a drop drops the names derived from it.
  - Text starts at `.read_text()` on a path with a `.md` literal or a
    markdown-path name. A path rooted at a fixture parameter (`tmp_path /
    "x.md"`) is no committed file.
  - A loader is a function that returns markdown text; a transform returns it
    when passed markdown text. They are found in the test module, in its own
    directory's conftest.py and `*_helpers.py` files, and in the seeded modules
    (skill_doc_helpers, _agent_text_helpers). Parent conftests are not
    searched. Calls through an imported helper module count.
  - The `str` methods in TEXT_STR_METHODS keep text as text, and so does
    `"sep".join(...)` of text or of a text list. `split`, `rsplit` and
    `splitlines` give sequences, so `"x" in parts` tests membership per item.
  - On `re` or a compiled pattern, `sub`, `subn` and `findall` give text (a
    `subn` tuple and a `findall` list test membership per item), and `search`,
    `match`, `fullmatch` and `finditer` give matches whose `group` and `groups`
    are text. A presence check calls one of the first three on a regex receiver
    with markdown text as a positional or keyword argument.
  - A list is text when it is only filled, with text, by `append`, `extend` or
    `+=`, and never escapes: aliased, passed to a call other than a join, or
    changed from a nested function.
  - A prose check is an `assert_*` function in a helper file whose every assert
    is a presence check on text from its parameters or its own loaders. A call
    to it that passes markdown text counts as a presence check.

A test with a `# contract-pin: <category>: <detail>` comment on the line above
its `def` (or first decorator) is `marked` when the category is valid and the
detail is not empty. `fix:<sha>` needs a `fix` commit that is an ancestor of
origin/main; otherwise `marker_error` says why.

A test name defined in 3 or more audited modules gets `repeated_name: true`.
The allowlist (scripts/test_audit_allowlist.json) names repeated tests that
are accepted; it must hold exact names with a reason, and exits 2 otherwise.
It validates entries only: an allowlisted name still has `repeated_name: true`.

Usage:
    python3 scripts/test_audit.py [--dir DIR ...] [--glob PATTERN ...]
        [--class CLASS] [--unmarked] [--count] [--format json|text]
        [--allowlist PATH] [--deleted-since REF] [--changed-since REF | --gate]
        [--measure HEADING]

With neither --dir nor --glob the ten test directories are audited; that full
scope is the only one where a stale allowlist entry is an error. Stdout is
deterministic JSON sorted by (path, line), or a per-file table with
`--format text`; `--count` prints a bare integer. `--deleted-since REF` lists
tests in the --dir directories at REF that are gone now, as JSON under the key
"deleted" sorted by (path, name); it needs --dir (or no filter) because --glob
alone names no directory. `--changed-since REF` audits only the tests in the
--dir directories (or the ten) that are new since the merge-base of REF and
HEAD or whose body AST differs; a test in a file that `git diff -M` renamed is
compared with its old file, and whitespace or comment edits and added markers
are no change, but a removed or invalidated valid marker is. A `fix:` marker
on a test that is new is invalid. `--gate` is `--changed-since origin/main`
that exits 1, naming each changed unmarked prose pin and each changed trivial
assert with the three fixes (docs/test-shape-audit.md); a REF that is not a
commit exits 2, and so does `--gate` with another `--changed-since` REF. `--glob`
matches outside the --dir directories or in a `fixtures` directory are left out
of `--changed-since`. `--measure HEADING`
prints the markdown baseline report (test count, median wall time of three
runs, prose-pin churn) over the ten directories, minus the two files that
scripts/ci-local.sh ignores, and ignores the filter flags.
Every bad input exits 2 with a message on stderr and nothing on stdout.
Stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import glob
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field, fields, replace
from fnmatch import fnmatch
from functools import cache
from pathlib import Path, PurePosixPath
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[1]

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2

SHAPE_PROSE_PIN = "prose-pin"
SHAPE_TRIVIAL = "trivial-assert"
SHAPE_BEHAVIOR = "behavior"
SHAPE_CHOICES = (SHAPE_PROSE_PIN, SHAPE_TRIVIAL, SHAPE_BEHAVIOR)

FORMAT_JSON = "json"
FORMAT_TEXT = "text"
DEFAULT_DIRS = (
    "plugins/dev-team/tests",
    "tests/repo",
    "tests/agents",
    "tests/commands",
    "tests/docs",
    "tests/knowledge",
    "tests/stack_aware",
    "tests/skills",
    "tests/scripts",
    "tests/hooks",
)
# The files scripts/ci-local.sh leaves out of its pytest run; --measure skips them too.
DEFAULT_IGNORES = (
    "tests/scripts/test_csharp_stryker_net_wrapper.py",
    "tests/scripts/test_csharp_stryker_net_status_loop.py",
)
ERROR_PREFIX = "test_audit: "
GATE_DOC = "docs/test-shape-audit.md"

REPEATED_NAME_MIN_MODULES = 3
DEFAULT_ALLOWLIST = REPO_ROOT / "scripts" / "test_audit_allowlist.json"
GLOB_CHARACTERS = frozenset("*?[]")

MARKDOWN_SUFFIX = ".md"
READ_TEXT_METHOD = "read_text"
TEST_FUNCTION_PREFIX = "test_"
TEST_CLASS_PREFIX = "Test"
EXCLUDED_COMPONENT = "fixtures"
TEST_FILE_PATTERNS = ("test_*.py", "*_test.py")
REGEX_PRESENCE_FUNCTIONS = frozenset({"search", "match", "fullmatch"})
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFINITION_NODES = (*FUNCTION_NODES, ast.ClassDef, ast.Lambda)
CONFTEST_NAME = "conftest.py"
SIBLING_HELPER_PATTERN = "*_helpers.py"
# Helper modules whose markdown loaders are known up front; they live outside
# the directory of most tests that import them.
SEEDED_HELPER_MODULES = ("skill_doc_helpers", "_agent_text_helpers")
TRIVIAL_CALL_ARITY = {"callable": 1, "isinstance": 2}
ASSERT_HELPER_PREFIX = "assert_"
RAISES_NAME = "raises"
JOIN_METHOD = "join"
COMPILE_METHOD = "compile"
LIST_BUILTIN = "list"
INSERT_METHOD = "insert"
APPEND_METHOD = "append"
EXTEND_METHOD = "extend"
# `str` methods that return text when called on text.
TEXT_STR_METHODS = frozenset(
    {
        "strip",
        "lstrip",
        "rstrip",
        "lower",
        "upper",
        "casefold",
        "title",
        "capitalize",
        "swapcase",
        "splitlines",
        "split",
        "rsplit",
        "partition",
        "rpartition",
        "replace",
        "removeprefix",
        "removesuffix",
        "expandtabs",
        JOIN_METHOD,
    }
)
RE_MODULE = "re"
REGEX_TEXT_METHODS = frozenset({"sub", "subn", "findall"})
REGEX_MATCH_METHODS = frozenset({"search", "match", "fullmatch", "finditer"})
MATCH_TEXT_METHODS = frozenset({"group", "groups"})
LIST_FILL_METHODS = frozenset({APPEND_METHOD, EXTEND_METHOD})

MARKER_PATTERN = re.compile(r"^#\s*contract-pin:(.*)$")
FIX_CATEGORY = "fix"
STRUCTURAL_CATEGORIES = frozenset(
    {"frontmatter", "allowed-tools", "path", "command", "schema-field", "anchor"}
)
SHA_MIN_LENGTH = 7
SHA_MAX_LENGTH = 40
SHA_PATTERN = re.compile(rf"[0-9a-f]{{{SHA_MIN_LENGTH},{SHA_MAX_LENGTH}}}")
FIX_SUBJECT_PATTERN = re.compile(r"^fix(\([^)]*\))?!?: ")
BASE_REF = "origin/main"
GIT_TIMEOUT_SECONDS = 10
GIT_BULK_TIMEOUT_SECONDS = 120
NUL = "\0"

CHURN_DAYS = 90
MEASURE_RUNS = 3
MEASURE_TIMEOUT_SECONDS = 3600
COLLECTED_PATTERN = re.compile(r"^(\d+) tests? collected", re.MULTILINE)
PYTHON_SUFFIX = ".py"
SECONDS_DECIMAL_PLACES = 1
OUTPUT_EXCERPT_CHARS = 80


class AuditError(Exception):
    """Bad input or an unusable environment; each arg is one stderr message."""


class CommandError(AuditError):
    """An external command could not start or ran out of time."""


class GateFailure(AuditError):
    """The gate found tests it blocks; each arg is one stderr message."""


@dataclass
class Scope:
    """Names known to hold markdown text or a markdown path.

    `loaders` return markdown text when called; `transforms` return it when
    called with markdown text. A bare call to either is a helper call, and so
    is a call through a `helper_modules` name (`guide_helpers.section(text)`).
    `pattern_names` hold compiled regexes, `match_names` hold match objects
    over text, and `list_names` hold lists whose items are all markdown text
    (only `join` reads them as text). A path rooted at a `fixture_names` name
    is not committed markdown, and a name bound to such a path is one too. `prose_checks` are `assert_*` helpers that only
    check presence on text, and `needle_names` may stand for a literal needle
    inside such a helper.
    """

    text_names: set[str] = field(default_factory=set)
    path_names: set[str] = field(default_factory=set)
    loaders: set[str] = field(default_factory=set)
    transforms: set[str] = field(default_factory=set)
    pattern_names: set[str] = field(default_factory=set)
    match_names: set[str] = field(default_factory=set)
    list_names: set[str] = field(default_factory=set)
    helper_modules: set[str] = field(default_factory=set)
    fixture_names: set[str] = field(default_factory=set)
    prose_checks: set[str] = field(default_factory=set)
    needle_names: set[str] = field(default_factory=set)

    def copy(self) -> Scope:
        return Scope(**{f.name: set(getattr(self, f.name)) for f in fields(self)})


@dataclass(frozen=True)
class AuditRow:
    """One audited test, in the shape of a report row."""

    path: str
    name: str
    line: int
    shape: str
    marked: bool = False
    marker_error: str | None = None
    repeated_name: bool = False
    qualified: str = ""  # `Class.method`, or the bare name; not in the report

    def to_json(self) -> dict:
        return {
            "path": self.path,
            "name": self.name,
            "line": self.line,
            "class": self.shape,
            "repeated_name": self.repeated_name,
            "marked": self.marked,
            "marker_error": self.marker_error,
        }


@dataclass(frozen=True)
class DeletedTest:
    path: str
    name: str

    def to_json(self) -> dict:
        return {"path": self.path, "name": self.name}


# --- markdown-source predicates -------------------------------------------


def is_markdown_literal(node: ast.AST) -> bool:
    """A string literal, or an f-string ending in a literal, that ends in .md."""
    if isinstance(node, ast.JoinedStr) and node.values:
        node = node.values[-1]
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.endswith(MARKDOWN_SUFFIX)
    )


def is_markdown_path_part(node: ast.AST, scope: Scope) -> bool:
    is_path_name = isinstance(node, ast.Name) and node.id in scope.path_names
    return is_path_name or is_markdown_literal(node)


def path_root(node: ast.AST) -> ast.AST:
    """The leftmost operand of a path: `a` in `a / "b"`, `a.parent`, `a.joinpath(b)`, `Path(a, b)`."""
    while True:
        if isinstance(node, ast.BinOp):
            node = node.left
        elif isinstance(node, (ast.Attribute, ast.Subscript)):
            node = node.value
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            node = node.func.value
        elif isinstance(node, ast.Call) and node.args:
            node = node.args[0]
        elif isinstance(node, ast.Call):
            node = node.func
        else:
            return node


def is_fixture_rooted(node: ast.AST, scope: Scope) -> bool:
    """A path under a fixture parameter (`tmp_path / "x.md"`) is no committed file."""
    root = path_root(node)
    return isinstance(root, ast.Name) and root.id in scope.fixture_names


def is_markdown_path(node: ast.AST, scope: Scope) -> bool:
    """A path expression with a .md literal or a markdown-path name anywhere in it."""
    return not is_fixture_rooted(node, scope) and any(
        is_markdown_path_part(child, scope) for child in ast.walk(node)
    )


def is_markdown_read(node: ast.AST, scope: Scope) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == READ_TEXT_METHOD
        and is_markdown_path(node.func.value, scope)
    )


def callee_name(call: ast.Call) -> str:
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return call.func.id if isinstance(call.func, ast.Name) else ""


def is_helper_call(node: ast.AST, helpers: set[str], scope: Scope) -> bool:
    """A call to one of `helpers`: bare, or through an imported helper module.

    `linter.check(text)` is not a call to a helper named `check`.
    """
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in helpers
    return (
        isinstance(func, ast.Attribute)
        and func.attr in helpers
        and isinstance(func.value, ast.Name)
        and func.value.id in scope.helper_modules
    )


def is_loader_call(node: ast.AST, scope: Scope) -> bool:
    return is_helper_call(node, scope.loaders, scope)


def passes_markdown_text(call: ast.Call, scope: Scope) -> bool:
    """Some positional or keyword argument of `call` is markdown text."""
    return any(
        is_markdown_text(arg, scope)
        for arg in (*call.args, *(kw.value for kw in call.keywords))
    )


def is_transform_call(node: ast.AST, scope: Scope) -> bool:
    """A call to a text-transform helper that is passed markdown text."""
    return is_helper_call(node, scope.transforms, scope) and passes_markdown_text(
        node, scope
    )


def is_compile_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == COMPILE_METHOD
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == RE_MODULE
    )


def is_regex_receiver(node: ast.AST, scope: Scope) -> bool:
    """The `re` module, a name bound to `re.compile(...)`, or that call itself."""
    if isinstance(node, ast.Name):
        return node.id == RE_MODULE or node.id in scope.pattern_names
    return is_compile_call(node)


def is_regex_call(node: ast.AST, methods: frozenset[str], scope: Scope) -> bool:
    """A `re` or compiled-pattern call, in `methods`, that is passed markdown text."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in methods
        and is_regex_receiver(node.func.value, scope)
        and passes_markdown_text(node, scope)
    )


def is_match_over_text(node: ast.AST, scope: Scope) -> bool:
    if isinstance(node, ast.Name):
        return node.id in scope.match_names
    return is_regex_call(node, REGEX_MATCH_METHODS, scope)


def is_match_group_call(node: ast.AST, scope: Scope) -> bool:
    """`m.group(...)` or `m.groups()` on a match object over markdown text."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in MATCH_TEXT_METHODS
        and is_match_over_text(node.func.value, scope)
    )


def is_text_derivation_call(node: ast.AST, scope: Scope) -> bool:
    """A `str` method that keeps markdown text as text: `text.strip()`.

    Any other call on text (`validate(text)`, `yaml.safe_load(text)`) returns
    something else, so its result is not text. `"\n".join(lines)` is text when
    `lines` is.
    """
    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in TEXT_STR_METHODS
    ):
        return False
    if is_markdown_text(node.func.value, scope):
        return True
    return (
        node.func.attr == JOIN_METHOD
        and is_literal_needle(node.func.value)
        and any(
            is_markdown_text(arg, scope) or is_text_list(arg, scope)
            for arg in node.args
        )
    )


def is_text_list(node: ast.AST, scope: Scope) -> bool:
    return isinstance(node, ast.Name) and node.id in scope.list_names


def is_markdown_text(node: ast.AST, scope: Scope) -> bool:
    if isinstance(node, ast.Name):
        return node.id in scope.text_names
    if isinstance(node, ast.Subscript):
        return is_markdown_text(node.value, scope)
    if isinstance(node, ast.BinOp):
        return is_markdown_text(node.left, scope) or is_markdown_text(node.right, scope)
    return (
        is_markdown_read(node, scope)
        or is_loader_call(node, scope)
        or is_transform_call(node, scope)
        or is_regex_call(node, REGEX_TEXT_METHODS, scope)
        or is_match_group_call(node, scope)
        or is_text_derivation_call(node, scope)
    )


# --- assert predicates ----------------------------------------------------


def is_literal_needle(node: ast.AST) -> bool:
    is_string = isinstance(node, ast.Constant) and isinstance(node.value, str)
    return is_string or isinstance(node, ast.JoinedStr)


def is_needle(node: ast.AST, scope: Scope) -> bool:
    """A literal, or a name that stands for one inside a prose-check helper."""
    return is_literal_needle(node) or (
        isinstance(node, ast.Name) and node.id in scope.needle_names
    )


def is_membership_presence(node: ast.AST, scope: Scope) -> bool:
    """`"lit" in text`, `"lit" not in text`, or the f-string forms."""
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], (ast.In, ast.NotIn))
        and is_needle(node.left, scope)
        and is_markdown_text(node.comparators[0], scope)
    )


def is_regex_presence(node: ast.AST, scope: Scope) -> bool:
    """`re.search|match|fullmatch(pattern, text)` on markdown text."""
    return is_regex_call(node, REGEX_PRESENCE_FUNCTIONS, scope)


def is_negation(node: ast.AST) -> bool:
    return isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)


def is_none_comparison(node: ast.AST) -> bool:
    """`x is None` or `x is not None`."""
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], (ast.Is, ast.IsNot))
        and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value is None
    )


def is_presence_check(node: ast.AST, scope: Scope) -> bool:
    """A presence check, possibly negated, None-compared, or and/or-combined."""
    if is_negation(node):
        return is_presence_check(node.operand, scope)
    if is_none_comparison(node):
        return is_presence_check(node.left, scope)
    if isinstance(node, ast.BoolOp):
        return all(is_presence_check(value, scope) for value in node.values)
    return is_membership_presence(node, scope) or is_regex_presence(node, scope)


def is_trivial_check(node: ast.AST) -> bool:
    """`callable(x)`, `isinstance(x, T)` (T may be a tuple), or `x is not None`."""
    if isinstance(node, ast.Call):
        arity = TRIVIAL_CALL_ARITY.get(callee_name(node))
        return (
            isinstance(node.func, ast.Name)
            and len(node.args) == arity
            and not node.keywords
        )
    return is_none_comparison(node) and isinstance(node.ops[0], ast.IsNot)


def uses_behavior_helper(func: ast.AST, prose_checks: list[ast.Call] = ()) -> bool:
    """A `pytest.raises`, `mock.assert_*`, or `assert_*` helper call.

    A call in `prose_checks` is a presence check, not a behavior helper.
    """
    checks = {id(call) for call in prose_checks}
    names = (
        callee_name(n)
        for n in ast.walk(func)
        if isinstance(n, ast.Call) and id(n) not in checks
    )
    return any(
        name == RAISES_NAME or name.startswith(ASSERT_HELPER_PREFIX) for name in names
    )


# --- scope building -------------------------------------------------------


def bound_names(target: ast.AST) -> list[str]:
    """Every name an assignment or `for` target binds, through tuples and `*rest`."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for element in target.elts for name in bound_names(element)]
    if isinstance(target, ast.Starred):
        return bound_names(target.value)
    return []


BINDING_NODES = (
    ast.Assign,
    ast.AnnAssign,
    ast.For,
    ast.AsyncFor,
    ast.NamedExpr,
    ast.With,
    ast.AsyncWith,
    ast.ExceptHandler,
)


def binding_parts(node: ast.AST) -> list[tuple[list[str], ast.AST | None]]:
    """(names bound, expression they take their value from) per binding.

    The value is None for an `except ... as` target: nothing derives it.
    """
    if isinstance(node, ast.Assign):
        names = [n for target in node.targets for n in bound_names(target)]
        return [(names, node.value)]
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return [(bound_names(node.target), node.value)]
    if isinstance(node, (ast.For, ast.AsyncFor)):
        return [(bound_names(node.target), node.iter)]
    if isinstance(node, ast.NamedExpr):
        return [(bound_names(node.target), node.value)]
    if isinstance(node, (ast.With, ast.AsyncWith)):
        return [
            (bound_names(item.optional_vars), item.context_expr)
            for item in node.items
            if item.optional_vars is not None
        ]
    if isinstance(node, ast.ExceptHandler) and node.name:
        return [([node.name], None)]
    return []


def record_binding(names: list[str], value: ast.AST | None, scope: Scope) -> None:
    if value is None:
        return
    if is_markdown_text(value, scope):
        scope.text_names.update(names)
    elif is_compile_call(value):
        scope.pattern_names.update(names)
    elif is_match_over_text(value, scope):
        scope.match_names.update(names)
    elif is_markdown_path(value, scope):
        scope.path_names.update(names)
    elif is_fixture_rooted(value, scope):
        scope.fixture_names.update(names)


def walk_shallow(nodes: list[ast.AST], with_definitions: bool = False):
    """Every node under `nodes`, not descending into nested definitions.

    With `with_definitions`, the nested definitions themselves are yielded too.
    """
    pending = list(nodes)
    while pending:
        node = pending.pop()
        if isinstance(node, DEFINITION_NODES):
            if with_definitions:
                yield node
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


def bindings_in(nodes: list[ast.AST]) -> list[ast.AST]:
    found = [node for node in walk_shallow(nodes) if isinstance(node, BINDING_NODES)]
    return sorted(found, key=lambda n: (n.lineno, n.col_offset))


def apply_binding(node: ast.AST, scope: Scope) -> None:
    for names, value in binding_parts(node):
        record_binding(names, value, scope)


def is_empty_list(node: ast.AST) -> bool:
    is_literal = isinstance(node, ast.List) and not node.elts
    is_call = (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == LIST_BUILTIN
        and not node.args
    )
    return is_literal or is_call


def is_compiled_pattern(value: ast.AST, scope: Scope) -> bool:
    return is_compile_call(value)


def is_list_start(value: ast.AST, scope: Scope) -> bool:
    return is_empty_list(value)


TEXT_NAMES = "text_names"
FIXTURE_NAMES = "fixture_names"
# (Scope field, whether a binding to `value` makes a name of that kind)
NAME_KINDS = (
    (TEXT_NAMES, is_markdown_text),
    ("path_names", is_markdown_path),
    ("pattern_names", is_compiled_pattern),
    ("match_names", is_match_over_text),
    ("list_names", is_list_start),
    (FIXTURE_NAMES, is_fixture_rooted),
)
# A parameter shadows an outer name of these kinds; a fixture parameter is one.
SHADOWED_FIELDS = tuple(
    field_name for field_name, _ in NAME_KINDS if field_name != FIXTURE_NAMES
)


def non_kind_parameters(
    field_name: str, parameters: set[str], text_parameters: set[str]
) -> set[str]:
    """The parameters that are not names of kind `field_name`."""
    if field_name == TEXT_NAMES:
        return parameters - text_parameters
    if field_name == FIXTURE_NAMES:
        return text_parameters
    return parameters


def drop_mixed_names(
    nodes: list[ast.AST],
    scope: Scope,
    parameters: set[str],
    text_parameters: set[str],
) -> None:
    """Keep a name of each kind only when every binding of it in `nodes` is of that kind.

    A parameter counts as a binding that is not of the kind; a text parameter
    counts as one that is text. Dropping a name can make a name derived from
    it drop too, so repeat until nothing more drops.
    """
    bindings = [part for node in bindings_in(nodes) for part in binding_parts(node)]
    while True:
        dropped = False
        for field_name, derives in NAME_KINDS:
            names = getattr(scope, field_name)
            foreign = {
                name
                for bound, value in bindings
                if value is None or not derives(value, scope)
                for name in bound
            }
            foreign |= non_kind_parameters(field_name, parameters, text_parameters)
            mixed = names & foreign
            if mixed:
                names -= mixed
                dropped = True
        if not dropped:
            return


def single_empty_list_names(nodes: list[ast.AST]) -> set[str]:
    """Names bound once, to an empty list."""
    bound: list[str] = []
    empty: set[str] = set()
    for node in bindings_in(nodes):
        for names, value in binding_parts(node):
            bound.extend(names)
            if value is not None and is_empty_list(value):
                empty.update(names)
    return {name for name in empty if bound.count(name) == 1}


def is_text_items(node: ast.AST, scope: Scope) -> bool:
    """Markdown text, or a non-empty list/tuple/set literal of it."""
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return bool(node.elts) and all(is_markdown_text(e, scope) for e in node.elts)
    return is_markdown_text(node, scope)


def is_item_store(node: ast.AST, name: str) -> bool:
    """An assignment to `name[...]`."""
    if not isinstance(node, (ast.Assign, ast.AnnAssign)):
        return False
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    return any(
        isinstance(t, ast.Subscript)
        and isinstance(t.value, ast.Name)
        and t.value.id == name
        for t in targets
    )


def list_fill(node: ast.AST, name: str) -> tuple[str, ast.AST] | None:
    """(method, value) when `node` is `name.append(x)`, `name.extend(x)` or `name += x`."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == name
        and node.func.attr in LIST_FILL_METHODS
        and len(node.args) == 1
    ):
        return node.func.attr, node.args[0]
    is_add = isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add)
    if is_add and isinstance(node.target, ast.Name) and node.target.id == name:
        return EXTEND_METHOD, node.value
    return None


def changes_list_otherwise(node: ast.AST, name: str) -> bool:
    """`name.insert(...)`, `name[i] = ...`, or `name -= ...`."""
    is_insert = (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == name
        and node.func.attr == INSERT_METHOD
    )
    is_other_augment = (
        isinstance(node, ast.AugAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == name
        and not isinstance(node.op, ast.Add)
    )
    return is_insert or is_other_augment or is_item_store(node, name)


def is_text_fill(fill: tuple[str, ast.AST], scope: Scope) -> bool:
    method, value = fill
    if method == APPEND_METHOD:
        return is_markdown_text(value, scope)
    return is_text_items(value, scope)


def is_join_call(node: ast.AST) -> bool:
    """`"sep".join(...)`: the one call that reads a list without keeping it."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == JOIN_METHOD
        and is_literal_needle(node.func.value)
    )


def is_name(node: ast.AST, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def list_escapes(nodes: list[ast.AST], name: str) -> bool:
    """`name` is aliased, passed to a call other than a join, or changed from a nested definition.

    Any of these lets code the fill check cannot see put a non-text item in.
    """
    every = [n for root in nodes for n in ast.walk(root)]
    passed = any(
        isinstance(n, ast.Call)
        and not is_join_call(n)
        and any(is_name(a, name) for a in (*n.args, *(k.value for k in n.keywords)))
        for n in every
    )
    aliased = any(
        is_name(n.value, name)
        for n in every
        if isinstance(n, (ast.Assign, ast.AnnAssign, ast.NamedExpr))
    )
    nested = [
        n
        for n in walk_shallow(nodes, with_definitions=True)
        if isinstance(n, DEFINITION_NODES)
    ]
    changed = any(
        list_fill(inner, name) or changes_list_otherwise(inner, name)
        for definition in nested
        for inner in ast.walk(definition)
    )
    return passed or aliased or changed


def is_text_list_name(nodes: list[ast.AST], name: str, scope: Scope) -> bool:
    """`name` is only ever filled, and only with markdown text, and never escapes."""
    walked = list(walk_shallow(nodes))
    if any(changes_list_otherwise(node, name) for node in walked):
        return False
    fills = [fill for node in walked if (fill := list_fill(node, name))]
    return (
        bool(fills)
        and all(is_text_fill(fill, scope) for fill in fills)
        and not list_escapes(nodes, name)
    )


def add_text_lists(nodes: list[ast.AST], scope: Scope, parameters: set[str]) -> bool:
    """Record lists filled only with markdown text; True if any was new.

    A parameter is never a list of text: it is bound before the body runs.
    """
    candidates = single_empty_list_names(nodes) - scope.list_names - parameters
    found = {name for name in candidates if is_text_list_name(nodes, name, scope)}
    scope.list_names |= found
    return bool(found)


def build_scope(
    nodes: list[ast.AST],
    base: Scope,
    parameters: set[str] = frozenset(),
    text_parameters: set[str] = frozenset(),
) -> Scope:
    """`base` plus the names `nodes` bind. `parameters` are bound on entry; the
    `text_parameters` among them hold markdown text.

    A list name `nodes` rebinds is not inherited: it qualifies again through
    its own fills, as a local `LINES = []` beside a module-level `LINES` must.
    """
    scope = base.copy()
    scope.list_names -= {
        name
        for node in bindings_in(nodes)
        for names, _ in binding_parts(node)
        for name in names
    }
    while True:
        for node in bindings_in(nodes):
            apply_binding(node, scope)
        drop_mixed_names(nodes, scope, parameters, text_parameters)
        if not add_text_lists(nodes, scope, parameters):
            return scope


# --- test discovery and classification ------------------------------------


def is_test_function(node: ast.AST) -> bool:
    return isinstance(node, FUNCTION_NODES) and node.name.startswith(
        TEST_FUNCTION_PREFIX
    )


def iter_qualified_tests(tree: ast.Module):
    """(qualified name, function node) of each test: `Class.method`, or the bare name."""
    for node in tree.body:
        if is_test_function(node):
            yield node.name, node
        elif isinstance(node, ast.ClassDef) and node.name.startswith(TEST_CLASS_PREFIX):
            yield from (
                (f"{node.name}.{n.name}", n) for n in node.body if is_test_function(n)
            )


def collect_asserts(func: ast.AST) -> list[ast.Assert]:
    """Assert statements in `func`, not descending into nested definitions."""
    return [n for n in walk_shallow(func.body) if isinstance(n, ast.Assert)]


def parameter_names(func: ast.AST) -> list[str]:
    args = func.args
    return [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]


def scope_with_parameters(
    func: ast.AST, outer: Scope, text_parameters: set[str]
) -> Scope:
    """`func`'s body scope. A parameter outside `text_parameters` is not text.

    It shadows an outer text name, and a text rebinding of it does not make it
    text.
    """
    parameters = set(parameter_names(func))
    base = outer.copy()
    for field_name in SHADOWED_FIELDS:
        getattr(base, field_name).difference_update(parameters)
    base.text_names |= text_parameters
    return build_scope(func.body, base, parameters, text_parameters)


def function_scope(func: ast.AST, module_scope: Scope) -> Scope:
    """Module scope plus fixture parameters that resolve to a loader.

    Every other parameter is a fixture, and no path under one is committed markdown.
    """
    parameters = set(parameter_names(func))
    loaders = parameters & module_scope.loaders
    outer = module_scope.copy()
    outer.fixture_names = parameters - loaders
    return scope_with_parameters(func, outer, loaders)


def prose_check_calls(func: ast.AST, scope: Scope) -> list[ast.Call]:
    """Calls to a prose-check helper that pass it markdown text."""
    return [
        node
        for node in walk_shallow(func.body)
        if is_helper_call(node, scope.prose_checks, scope)
        and passes_markdown_text(node, scope)
    ]


def is_prose_pin(func: ast.AST, module_scope: Scope) -> bool:
    scope = function_scope(func, module_scope)
    asserts = collect_asserts(func)
    checks = prose_check_calls(func, scope)
    return (
        bool(asserts or checks)
        and all(is_presence_check(a.test, scope) for a in asserts)
        and not uses_behavior_helper(func, checks)
    )


# --- loader helpers -------------------------------------------------------


def returns_markdown_text(
    func: ast.AST, module_scope: Scope, *, parameters_are_text: bool
) -> bool:
    """`func` returns markdown text, taking its parameters to be text or not."""
    parameters = set(parameter_names(func)) if parameters_are_text else set()
    scope = scope_with_parameters(func, module_scope, parameters)
    return any(
        isinstance(node, (ast.Return, ast.Yield))
        and node.value is not None
        and is_markdown_text(node.value, scope)
        for node in walk_shallow(func.body)
    )


def find_text_helpers(
    tree: ast.Module,
    known_loaders: set[str],
    known_transforms: set[str],
    helper_modules: set[str] | None = None,
) -> tuple[set[str], set[str]]:
    """Module functions that return markdown text: (loaders, transforms).

    A loader returns text on its own. A transform returns text when its
    parameters are text, so only a call that passes text counts. Both sets
    only grow, so the loop ends; a function calling itself needs no guard.
    """
    functions = [
        n
        for n in tree.body
        if isinstance(n, FUNCTION_NODES) and not is_test_function(n)
    ]
    loaders, transforms = set(known_loaders), set(known_transforms)
    while True:
        scope = build_scope(
            tree.body,
            Scope(
                loaders=loaders,
                transforms=transforms,
                helper_modules=helper_modules or set(),
            ),
        )
        found_loaders = {
            f.name
            for f in functions
            if f.name not in loaders
            and returns_markdown_text(f, scope, parameters_are_text=False)
        }
        found_transforms = {
            f.name
            for f in functions
            if f.name not in transforms
            and returns_markdown_text(f, scope, parameters_are_text=True)
        }
        if not (found_loaders or found_transforms):
            return loaders, transforms
        loaders |= found_loaders
        transforms |= found_transforms


def imported_module_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


@cache
def seeded_module_path(name: str, repo_root: Path) -> Path | None:
    return next(iter(sorted((repo_root / "tests").rglob(f"{name}.py"))), None)


def is_prose_check_helper(func: ast.AST, module_scope: Scope) -> bool:
    """An `assert_*` function whose every assert is a presence check on text.

    Its parameters count as markdown text, and as needles, so `assert phrase in
    text` is a presence check; text from its own loaders counts too.
    """
    parameters = set(parameter_names(func))
    outer = module_scope.copy()
    outer.needle_names = set(parameters)
    scope = scope_with_parameters(func, outer, parameters)
    asserts = collect_asserts(func)
    return (
        func.name.startswith(ASSERT_HELPER_PREFIX)
        and bool(asserts)
        and all(is_presence_check(a.test, scope) for a in asserts)
        and not uses_behavior_helper(func)
    )


class HelperNames(NamedTuple):
    loaders: frozenset[str] = frozenset()
    transforms: frozenset[str] = frozenset()
    prose_checks: frozenset[str] = frozenset()


@cache
def file_text_helpers(path: Path) -> HelperNames:
    """The loaders, transforms and prose checks defined in a helper file."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return HelperNames()
    loaders, transforms = find_text_helpers(tree, set(), set())
    scope = build_scope(tree.body, Scope(loaders=loaders, transforms=transforms))
    prose_checks = {
        f.name
        for f in tree.body
        if isinstance(f, FUNCTION_NODES) and is_prose_check_helper(f, scope)
    }
    return HelperNames(
        frozenset(loaders), frozenset(transforms), frozenset(prose_checks)
    )


@cache
def directory_helper_files(directory: Path) -> tuple[Path, ...]:
    """The conftest.py and sibling *_helpers.py files of one test directory."""
    candidates = [directory / CONFTEST_NAME, *directory.glob(SIBLING_HELPER_PATTERN)]
    return tuple(sorted({c for c in candidates if c.is_file()}))


def helper_files(path: Path, tree: ast.Module, repo_root: Path) -> list[Path]:
    """The test's conftest.py, sibling *_helpers.py files, and seeded modules."""
    imported = imported_module_names(tree)
    seeded = [
        seeded_module_path(m, repo_root) for m in SEEDED_HELPER_MODULES if m in imported
    ]
    candidates = [*directory_helper_files(path.parent), *seeded]
    return sorted({c for c in candidates if c and c.is_file() and c != path})


def imported_helper_modules(tree: ast.Module, helpers: list[Path]) -> set[str]:
    """Names the module binds to a helper module: `import h`, `from pkg import h`."""
    stems = {helper.stem for helper in helpers}
    return {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
        if alias.name in stems
    }


def module_scope_for(path: Path, tree: ast.Module, repo_root: Path) -> Scope:
    known_loaders: set[str] = set()
    known_transforms: set[str] = set()
    prose_checks: set[str] = set()
    helpers = helper_files(path, tree, repo_root)
    for helper in helpers:
        names = file_text_helpers(helper)
        known_loaders |= names.loaders
        known_transforms |= names.transforms
        prose_checks |= names.prose_checks
    modules = imported_helper_modules(tree, helpers)
    loaders, transforms = find_text_helpers(
        tree, known_loaders, known_transforms, modules
    )
    return build_scope(
        tree.body,
        Scope(
            loaders=loaders,
            transforms=transforms,
            helper_modules=modules,
            prose_checks=prose_checks,
        ),
    )


def is_trivial_assert(func: ast.AST) -> bool:
    asserts = collect_asserts(func)
    return (
        bool(asserts)
        and all(is_trivial_check(a.test) for a in asserts)
        and not uses_behavior_helper(func)
    )


def classify(func: ast.AST, module_scope: Scope) -> str:
    """Precedence: prose-pin, then trivial-assert, else behavior."""
    if is_prose_pin(func, module_scope):
        return SHAPE_PROSE_PIN
    if is_trivial_assert(func):
        return SHAPE_TRIVIAL
    return SHAPE_BEHAVIOR


# --- external commands ------------------------------------------------------


def run_command(
    command: list[str],
    cwd: Path,
    timeout: float,
    stdin: bytes | None = None,
    text: bool = True,
) -> subprocess.CompletedProcess:
    """Run `command` in `cwd`; raises CommandError when it cannot start or times out.

    On POSIX the command leads its own process group, and a timeout kills the
    whole group, so a grandchild cannot outlive the audit. An interrupt or any
    other error while it runs kills the group too, then propagates.
    """
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=None if stdin is None else subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=text,
            start_new_session=os.name == "posix",
        )
    except OSError as error:
        raise CommandError(f"cannot run {' '.join(command)}: {error}") from error
    try:
        stdout, stderr = process.communicate(stdin, timeout=timeout)
    except BaseException as error:
        kill_process_tree(process)
        process.communicate()
        if isinstance(error, subprocess.TimeoutExpired):
            raise CommandError(
                f"{' '.join(command)} timed out after {timeout} s"
            ) from error
        raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def kill_process_tree(process: subprocess.Popen) -> None:
    """SIGKILL the process group `process` leads; a plain kill where there are none.

    The group is already empty when killpg raises ProcessLookupError, or when
    macOS raises PermissionError because only the unreaped leader is left; a
    group with a live member is still killed.
    """
    if os.name != "posix":
        process.kill()
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def run_git(
    cwd: Path, args: list[str], timeout: float | None = None
) -> subprocess.CompletedProcess:
    limit = GIT_TIMEOUT_SECONDS if timeout is None else timeout
    return run_command(["git", *args], cwd, limit)


def resolve_base_ref(repo_root: Path) -> str:
    """The commit `BASE_REF` names in `repo_root`, as a sha; raises AuditError."""
    return verify_ref(repo_root, BASE_REF)


def resolve_marker_base_ref(repo_root: Path) -> str:
    """`BASE_REF` as a sha, or the name itself when it does not resolve.

    An audit with no fix markers needs no `origin/main`, so a missing ref or a
    timeout is not an error here: each fix marker reports it for itself.
    """
    try:
        return resolve_base_ref(repo_root)
    except AuditError:
        return BASE_REF


# --- contract-pin markers -------------------------------------------------


def fix_commit_history_error(
    sha: str, repo_root: Path, marker_base_ref: str
) -> str | None:
    """Why `sha` is not a fix commit reachable from `marker_base_ref`; None when it is."""
    subject_result = run_git(
        repo_root, ["show", "-s", "--format=%s", "--end-of-options", sha]
    )
    if subject_result.returncode != 0:
        return f"fix commit {sha} not found"
    if not FIX_SUBJECT_PATTERN.match(subject_result.stdout.strip()):
        return f"fix commit {sha} subject does not start with fix"
    ancestry = run_git(
        repo_root,
        ["merge-base", "--is-ancestor", "--end-of-options", sha, marker_base_ref],
    )
    if ancestry.returncode != 0:
        return f"fix commit {sha} is not an ancestor of {BASE_REF}"
    return None


@cache
def fix_commit_error(sha: str, repo_root: Path, marker_base_ref: str) -> str | None:
    """Why `sha` is not a valid fix commit on `marker_base_ref`; None when it is.

    Git runs from `repo_root`, never from the audited file's directory. The
    repo and the ref are arguments so they are part of the cache key. A git
    timeout is cached as the verdict too, so a slow git costs one wait per sha
    per run.
    """
    if not SHA_PATTERN.fullmatch(sha):
        return (
            f"fix sha {sha!r} is not {SHA_MIN_LENGTH} to {SHA_MAX_LENGTH} "
            "lowercase hex characters"
        )
    try:
        return fix_commit_history_error(sha, repo_root, marker_base_ref)
    except CommandError as error:
        return f"fix commit {sha} could not be checked: {error}"


def marker_comment(func: ast.AST, lines: list[str]) -> str | None:
    """The `# contract-pin:` payload on the line above the def or decorator."""
    first_line = min([func.lineno, *(d.lineno for d in func.decorator_list)])
    first_index = first_line - 1
    if first_index < 1:
        return None
    match = MARKER_PATTERN.match(lines[first_index - 1].strip())
    return match.group(1).strip() if match else None


def marker_error(
    payload: str, repo_root: Path, marker_base_ref: str, is_new: bool = False
) -> str | None:
    """Why the marker payload is invalid; None when the marker is valid.

    A `fix:` marker is for a test that already exists on `marker_base_ref`, so on a
    test that is new in the diff it is invalid whatever the sha.
    """
    category, _, detail = payload.partition(":")
    category, detail = category.strip(), detail.strip()
    if not category:
        return "marker has no category"
    if category != FIX_CATEGORY and category not in STRUCTURAL_CATEGORIES:
        return f"unknown category {category!r}"
    if not detail:
        return f"marker category {category!r} has no detail"
    if category != FIX_CATEGORY:
        return None
    if is_new:
        names = ", ".join(sorted(STRUCTURAL_CATEGORIES))
        return f"a new test needs a structural category ({names})"
    return fix_commit_error(detail, repo_root, marker_base_ref)


def marker_fields(
    func: ast.AST,
    lines: list[str],
    repo_root: Path,
    marker_base_ref: str,
    is_new: bool = False,
) -> dict:
    payload = marker_comment(func, lines)
    if payload is None:
        return {"marked": False, "marker_error": None}
    error = marker_error(payload, repo_root, marker_base_ref, is_new)
    return {"marked": error is None, "marker_error": error}


def parse_module(path: Path, source: str) -> ast.Module:
    try:
        return ast.parse(source, filename=str(path))
    except SyntaxError as error:
        raise AuditError(f"cannot parse {display_path(path)}: {error}") from error


def classified_functions(
    path: Path, source: str, repo_root: Path
) -> list[tuple[str, ast.AST, str]]:
    """(qualified name, function node, shape) for each test in `source`; reads no git."""
    tree = parse_module(path, source)
    module_scope = module_scope_for(path, tree, repo_root)
    return [
        (qualified, func, classify(func, module_scope))
        for qualified, func in iter_qualified_tests(tree)
    ]


def classify_source(path: Path, source: str, repo_root: Path) -> list[AuditRow]:
    """Rows with a shape and no marker fields; reads no git."""
    module_path = display_path(path, repo_root)
    return [
        AuditRow(module_path, func.name, func.lineno, shape, qualified=qualified)
        for qualified, func, shape in classified_functions(path, source, repo_root)
    ]


def is_new_test(qualified: str, reference_names: Collection[str] | None) -> bool:
    """True when `qualified` is absent from the comparison; no comparison makes none new."""
    return reference_names is not None and qualified not in reference_names


def audited_functions(
    path: Path,
    source: str,
    repo_root: Path,
    marker_base_ref: str,
    reference_names: Collection[str] | None = None,
) -> list[tuple[str, ast.AST, AuditRow]]:
    """(qualified name, function node, row) for each test in `source`.

    A row has a shape and the marker's verdict. `reference_names` are the
    qualified names of the tests that exist at the comparison commit; a test
    outside them is new. None means no comparison, so no test is new.
    """
    module_path = display_path(path, repo_root)
    lines = source.splitlines()
    return [
        (
            qualified,
            func,
            AuditRow(
                module_path,
                func.name,
                func.lineno,
                shape,
                qualified=qualified,
                **marker_fields(
                    func,
                    lines,
                    repo_root,
                    marker_base_ref,
                    is_new_test(qualified, reference_names),
                ),
            ),
        )
        for qualified, func, shape in classified_functions(path, source, repo_root)
    ]


def audit_source(
    path: Path, source: str, repo_root: Path, marker_base_ref: str
) -> list[AuditRow]:
    """Rows with a shape and, for marked tests, the marker's verdict."""
    return [
        row for _, _, row in audited_functions(path, source, repo_root, marker_base_ref)
    ]


# --- repeated names and the allowlist ------------------------------------


def repeated_names(tests: list[AuditRow]) -> set[str]:
    """Test names defined in `REPEATED_NAME_MIN_MODULES` or more modules."""
    modules_by_name: dict[str, set[str]] = defaultdict(set)
    for test in tests:
        modules_by_name[test.name].add(test.path)
    return {
        name
        for name, modules in modules_by_name.items()
        if len(modules) >= REPEATED_NAME_MIN_MODULES
    }


def flag_repeated(tests: list[AuditRow], repeated: set[str]) -> list[AuditRow]:
    return [replace(test, repeated_name=test.name in repeated) for test in tests]


def load_allowlist(path: Path) -> list[dict]:
    """The `entries` list of the allowlist file; raises AuditError."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AuditError(f"cannot read allowlist {path}: {error}") from error
    entries = document.get("entries") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise AuditError(f'allowlist {path}: expected {{"entries": [...]}}')
    for index, entry in enumerate(entries):
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("name"), str)
            and isinstance(entry.get("reason"), str)
        ):
            raise AuditError(
                f'allowlist {path}: entry {index} needs string "name" and "reason"'
            )
    return entries


def entry_problems(entry: dict, repeated: set[str], full_scope: bool) -> list[str]:
    name = entry["name"]
    if GLOB_CHARACTERS & set(name):
        return ["glob pattern; entries are exact names"]
    problems = []
    if not entry["reason"].strip():
        problems.append("empty reason")
    if full_scope and name not in repeated:
        problems.append("matches no repeated name")
    return problems


def allowlist_errors(
    entries: list[dict], repeated: set[str], full_scope: bool
) -> list[str]:
    """One message per bad entry, in file order."""
    found = ((e["name"], entry_problems(e, repeated, full_scope)) for e in entries)
    return [
        f'allowlist entry "{name}": {"; ".join(problems)}'
        for name, problems in found
        if problems
    ]


# --- file discovery -------------------------------------------------------


def display_path(path: Path, repo_root: Path | None = None) -> str:
    try:
        return path.relative_to(repo_root or REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def is_excluded(relative: PurePosixPath) -> bool:
    return EXCLUDED_COMPONENT in relative.parts


def is_test_file_name(relative: str) -> bool:
    path = PurePosixPath(relative)
    return any(fnmatch(path.name, p) for p in TEST_FILE_PATTERNS) and not is_excluded(
        path
    )


def is_under_dirs_test_file(path: Path, dirs: list[str]) -> bool:
    """True when `path` is a test file, outside any `fixtures` directory, under one of `dirs`.

    These are the files a reference commit lists for `dirs`; a --glob match
    outside them has no reference to compare with.
    """
    for directory in dirs:
        with contextlib.suppress(ValueError):
            relative = path.relative_to(Path(directory).resolve())
            if is_test_file_name(relative.as_posix()):
                return True
    return False


def walk_test_files(root: Path) -> set[Path]:
    """Test files under `root`; a `fixtures` directory is pruned, not entered."""
    found: set[Path] = set()
    for directory, subdirectories, filenames in os.walk(root):
        subdirectories[:] = [d for d in subdirectories if d != EXCLUDED_COMPONENT]
        found.update(
            (Path(directory) / name).resolve()
            for name in filenames
            if is_test_file_name(name)
        )
    return found


def discover_files(dirs: list[str], globs: list[str]) -> list[Path]:
    found: set[Path] = set()
    for directory in dirs:
        found |= walk_test_files(Path(directory))
    for pattern in globs:
        found |= {Path(m).resolve() for m in glob.glob(pattern, recursive=True)}
    return sorted(found)


def default_dirs() -> list[str]:
    return [str(REPO_ROOT / directory) for directory in DEFAULT_DIRS]


def check_dirs(dirs: list[str]) -> None:
    missing = [d for d in dirs if not Path(d).is_dir()]
    if missing:
        raise AuditError(*(f"--dir {d} is not a directory" for d in missing))


# --- auditing -------------------------------------------------------------


def read_source(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise AuditError(f"cannot read {display_path(path)}: {error}") from error


def audit_files(
    paths: list[Path], repo_root: Path, marker_base_ref: str
) -> list[AuditRow]:
    tests = [
        test
        for path in paths
        for test in audit_source(path, read_source(path), repo_root, marker_base_ref)
    ]
    return sorted(tests, key=lambda t: (t.path, t.line))


def check_allowlist(path: Path, repeated: set[str], full_scope: bool) -> None:
    errors = allowlist_errors(load_allowlist(path), repeated, full_scope)
    if errors:
        raise AuditError(*errors)


def select_tests(
    tests: list[AuditRow], only_shape: str | None, unmarked: bool
) -> list[AuditRow]:
    return [
        t
        for t in tests
        if only_shape in (None, t.shape) and not (unmarked and t.marked)
    ]


# --- git history: the reference commit ------------------------------------

FETCH_HINT = "; fetch it first (for origin/main: git fetch origin main)"
HISTORY_HINT = "; fetch the full history (git fetch --unshallow)"


@dataclass(frozen=True)
class Reference:
    """The test sources at one commit, and the files `git diff -M` moved since."""

    sources: dict[Path, str]
    renamed_from: dict[Path, Path] = field(default_factory=dict)

    def source_of(self, path: Path) -> str | None:
        return self.sources.get(self.renamed_from.get(path, path))


def verify_ref(repo_dir: Path, ref: str, hint: str = "") -> str:
    """The sha of the commit `ref` names in `repo_dir`'s repository; raises AuditError."""
    not_a_commit = AuditError(
        f"{ref!r} is not a commit in {display_path(repo_dir)}{hint}"
    )
    if ref.startswith("-"):
        raise not_a_commit
    resolved = run_git(
        repo_dir,
        ["rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}"],
    )
    if resolved.returncode != 0:
        raise not_a_commit
    return resolved.stdout.strip()


def git_toplevel(repo_dir: Path) -> Path:
    resolved = run_git(repo_dir, ["rev-parse", "--show-toplevel"])
    if resolved.returncode != 0:
        raise AuditError(f"{display_path(repo_dir)} is not in a git repository")
    return Path(resolved.stdout.strip()).resolve()


def merge_base_with_head(git_root: Path, commit: str, ref: str) -> str:
    """The commit where HEAD left `commit`'s history; raises AuditError when none."""
    found = run_git(git_root, ["merge-base", "--end-of-options", commit, "HEAD"])
    if found.returncode != 0:
        raise AuditError(
            f"{ref!r} and HEAD have no common commit in "
            f"{display_path(git_root)}{HISTORY_HINT}"
        )
    return found.stdout.strip()


def is_scoped_test_file(path: str, scopes: list[str]) -> bool:
    """True when `path` is a test file under one of the repo-relative `scopes`."""
    for scope in scopes:
        prefix = "" if scope == "." else f"{scope}/"
        if path.startswith(prefix) and is_test_file_name(path[len(prefix) :]):
            return True
    return False


def scope_of(directory: str, git_root: Path) -> str:
    """`directory` as a path relative to `git_root`, in POSIX form."""
    try:
        return Path(directory).resolve().relative_to(git_root).as_posix()
    except ValueError as error:
        raise AuditError(f"{directory} is not inside {git_root}") from error


def list_test_blobs(commit: str, dirs: list[str], git_root: Path) -> dict[Path, str]:
    """Object id of each test file under `dirs` at `commit`, by absolute path."""
    scopes = [scope_of(directory, git_root) for directory in dirs]
    listing = run_git(
        git_root,
        [
            "ls-tree",
            "-r",
            "-z",
            "--full-name",
            "--end-of-options",
            commit,
            "--",
            *scopes,
        ],
        GIT_BULK_TIMEOUT_SECONDS,
    )
    if listing.returncode != 0:
        raise AuditError(f"cannot list the test files at {commit}")
    blobs = {}
    for entry in filter(None, listing.stdout.split(NUL)):
        metadata, _, relative = entry.partition("\t")
        _mode, kind, object_id = metadata.split()
        if kind == "blob" and is_scoped_test_file(relative, scopes):
            blobs[git_root / relative] = object_id
    return blobs


def parse_batch_output(output: bytes) -> list[str]:
    """Blob contents from `git cat-file --batch`: `<id> blob <size>\\n<bytes>\\n` each."""
    contents = []
    position = 0
    while position < len(output):
        header_end = output.find(b"\n", position)
        header = output[position:header_end].split() if header_end >= 0 else []
        if len(header) != 3 or header[1] != b"blob" or not header[2].isdigit():
            raise AuditError(
                f"unexpected git cat-file output: {output[position:][:OUTPUT_EXCERPT_CHARS]!r}"
            )
        start = header_end + 1
        end = start + int(header[2])
        contents.append(output[start:end].decode("utf-8", errors="replace"))
        position = end + 1  # a newline follows each blob
    return contents


def read_blobs(git_root: Path, object_ids: list[str]) -> list[str]:
    """The contents of `object_ids`, read by one `git cat-file --batch` process."""
    if not object_ids:
        return []
    request = "".join(f"{object_id}\n" for object_id in object_ids).encode()
    result = run_command(
        ["git", "cat-file", "--batch"],
        git_root,
        GIT_BULK_TIMEOUT_SECONDS,
        stdin=request,
        text=False,
    )
    if result.returncode != 0:
        raise AuditError(
            f"cannot read {len(object_ids)} files of {display_path(git_root)}"
        )
    return parse_batch_output(result.stdout)


def renames_since(commit: str, dirs: list[str], git_root: Path) -> dict[Path, Path]:
    """New path -> old path of each file `git diff -M` reports renamed since `commit`.

    Only the paths under `dirs` are diffed, so a rename across directories where
    one end is outside them is not found.
    """
    scopes = [scope_of(directory, git_root) for directory in dirs]
    diff = run_git(
        git_root,
        [
            "diff",
            "-M",
            "--name-status",
            "-z",
            "--diff-filter=R",
            "--end-of-options",
            commit,
            "--",
            *scopes,
        ],
        GIT_BULK_TIMEOUT_SECONDS,
    )
    if diff.returncode != 0:
        raise AuditError(f"cannot list the files renamed since {commit}")
    tokens = list(filter(None, diff.stdout.split(NUL)))
    return {
        (git_root / new).resolve(): (git_root / old).resolve()
        for old, new in zip(tokens[1::3], tokens[2::3], strict=True)
    }


def read_commit_sources(
    commit: str, dirs: list[str], git_root: Path
) -> dict[Path, str]:
    """The test sources under `dirs` at `commit`, by absolute path."""
    blobs = list_test_blobs(commit, dirs, git_root)
    contents = read_blobs(git_root, list(blobs.values()))
    return dict(zip(blobs, contents, strict=True))


def read_reference(ref: str, dirs: list[str], hint: str = "") -> Reference:
    """The test sources under `dirs` at `ref`, with the ref verified once."""
    repo_dir = Path(dirs[0]).resolve()
    commit = verify_ref(repo_dir, ref, hint)
    return Reference(read_commit_sources(commit, dirs, git_toplevel(repo_dir)))


def read_branch_reference(ref: str, dirs: list[str], hint: str = "") -> Reference:
    """The test sources under `dirs` at the commit where HEAD left `ref`'s history.

    What `ref` gained since is no change of the branch. The files `git diff -M`
    moved since that commit are listed too.
    """
    repo_dir = Path(dirs[0]).resolve()
    commit = verify_ref(repo_dir, ref, hint)
    git_root = git_toplevel(repo_dir)
    branch_point = merge_base_with_head(git_root, commit, ref)
    return Reference(
        read_commit_sources(branch_point, dirs, git_root),
        renames_since(branch_point, dirs, git_root),
    )


# --- git history: deleted tests -------------------------------------------


def deleted_tests(
    reference: Reference, current: list[AuditRow], repo_root: Path
) -> list[DeletedTest]:
    """(path, qualified name) of tests in `reference` that no audited test matches now.

    A method is named `Class.method`, so deleting one beside a same-named method
    of another class is reported; a function keeps its bare name.
    """
    now = {(t.path, t.qualified) for t in current}
    then = {
        (display_path(path, repo_root), qualified)
        for path, source in reference.sources.items()
        for qualified, _ in iter_qualified_tests(parse_module(path, source))
    }
    return [DeletedTest(path, name) for path, name in sorted(then - now)]


# --- git history: changed tests -------------------------------------------


@dataclass(frozen=True)
class FunctionVersion:
    digest: str
    marked: bool


def reference_tests(path: Path, source: str) -> list[tuple[str, ast.AST]]:
    """The tests of a reference file; none when it does not parse, so none count."""
    try:
        return list(iter_qualified_tests(parse_module(path, source)))
    except AuditError:
        return []


def earlier_versions(
    path: Path, source: str, repo_root: Path, marker_base_ref: str
) -> dict[str, list[FunctionVersion]]:
    """The versions of each test in `source` by qualified name; a name may repeat."""
    lines = source.splitlines()
    versions: dict[str, list[FunctionVersion]] = defaultdict(list)
    for qualified, func in reference_tests(path, source):
        marker = marker_fields(func, lines, repo_root, marker_base_ref)
        versions[qualified].append(FunctionVersion(ast.dump(func), marker["marked"]))
    return versions


def is_unchanged(digest: str, marked: bool, earlier: list[FunctionVersion]) -> bool:
    """True when an earlier version has the same body and no marker was lost."""
    return any(old.digest == digest and (marked or not old.marked) for old in earlier)


def reference_test_names(reference: Reference) -> frozenset[str]:
    """The qualified name of each test in any file of `reference` that parses."""
    return frozenset(
        qualified
        for path, source in reference.sources.items()
        for qualified, _ in reference_tests(path, source)
    )


def changed_rows(
    path: Path,
    source: str,
    earlier_source: str | None,
    reference_names: Collection[str],
    repo_root: Path,
    marker_base_ref: str,
) -> list[AuditRow]:
    """Rows of the tests in `source` that are new or changed since `earlier_source`.

    A test is changed when its body (the AST, so whitespace and comments do not
    count) differs from the same-named test of `earlier_source`, or its valid
    marker is gone. A marker added is no change. A test is new, for the
    fix-marker rule, when no file of the reference holds its qualified name.
    """
    earlier = earlier_versions(path, earlier_source or "", repo_root, marker_base_ref)
    return [
        row
        for qualified, func, row in audited_functions(
            path, source, repo_root, marker_base_ref, reference_names
        )
        if not is_unchanged(ast.dump(func), row.marked, earlier.get(qualified, []))
    ]


def audit_changed_files(
    paths: list[Path], since_ref: str, dirs: list[str], marker_base_ref: str
) -> list[AuditRow]:
    """Audit rows of the tests in `paths` that are new or changed since `since_ref`.

    `since_ref` is the comparison ref; `marker_base_ref` is the commit that fix
    markers must be reachable from.
    """
    reference = read_branch_reference(since_ref, dirs, FETCH_HINT)
    reference_names = None  # parsed once, when a file first differs from its copy
    rows = []
    for path in paths:
        source = read_source(path)
        earlier_source = reference.source_of(path)
        if source != earlier_source:
            if reference_names is None:
                reference_names = reference_test_names(reference)
            rows += changed_rows(
                path,
                source,
                earlier_source,
                reference_names,
                REPO_ROOT,
                marker_base_ref,
            )
    return sorted(rows, key=lambda t: (t.path, t.line))


# --- the gate -------------------------------------------------------------


def is_blocked(test: AuditRow) -> bool:
    """True for an unmarked prose pin, and for any trivial assert however marked."""
    if test.shape == SHAPE_TRIVIAL:
        return True
    return test.shape == SHAPE_PROSE_PIN and not test.marked


def gate_findings(tests: list[AuditRow]) -> list[AuditRow]:
    return sorted(filter(is_blocked, tests), key=lambda t: (t.path, t.line))


def finding_reason(test: AuditRow) -> str:
    if test.shape == SHAPE_TRIVIAL:
        return "trivial assert: every assert only checks callable, isinstance, or is not None"
    if test.marker_error:
        return f"prose pin with a rejected contract-pin marker ({test.marker_error})"
    return "unmarked prose pin: every assert only checks that text appears in a markdown file"


def fix_guidance() -> str:
    categories = ", ".join([*sorted(STRUCTURAL_CATEGORIES), f"{FIX_CATEGORY}:<sha>"])
    return "\n".join(
        [
            "Fix each test one of three ways:",
            "  delete   remove the test",
            "  rewrite  assert a parsed field, path, command, or schema value, not prose",
            "  mark     (prose pins only) add '# contract-pin: <category>: <detail>' on the line",
            f"           above the def; allowed categories: {categories}",
            f"See {GATE_DOC}",
        ]
    )


def gate_messages(findings: list[AuditRow]) -> list[str]:
    lines = [f"{t.path}::{t.name}: {finding_reason(t)}" for t in findings]
    return [*lines, fix_guidance()]


# --- measurement report ---------------------------------------------------


def format_seconds(seconds: float) -> str:
    return f"{round(seconds, SECONDS_DECIMAL_PLACES):g}"


def format_measurement_report(
    heading: str, count: int, times: list[float], churn: int
) -> str:
    median = format_seconds(statistics.median(times))
    runs = ", ".join(format_seconds(t) for t in times)
    return "\n".join(
        [
            f"## {heading}",
            "",
            f"- Tests collected: {count}",
            f"- Median wall time over {len(times)} runs: {median} s (runs: {runs} s)",
            f"- Prose-pin churn (last {CHURN_DAYS} days): {churn}",
            "",
        ]
    )


def parse_collected_count(output: str) -> int:
    match = COLLECTED_PATTERN.search(output)
    if match is None:
        raise AuditError("pytest --collect-only printed no 'N tests collected' line")
    return int(match.group(1))


def commit_files(log: str) -> list[list[str]]:
    """File lists of each commit in a `--format=%x00%H --name-only` log."""
    chunks = (chunk for chunk in log.split(NUL) if chunk.strip())
    return [[ln for ln in chunk.splitlines()[1:] if ln] for chunk in chunks]


def is_foreign_python(path: str, test_dirs: list[str]) -> bool:
    """A .py file outside every test directory."""
    return path.endswith(PYTHON_SUFFIX) and not any(
        path.startswith(f"{d}/") for d in test_dirs
    )


def count_churn(log: str, prose_files: set[str], test_dirs: list[str]) -> int:
    """Commits touching a prose-pin file and no .py file outside `test_dirs`."""
    return sum(
        1
        for files in commit_files(log)
        if prose_files.intersection(files)
        and not any(is_foreign_python(f, test_dirs) for f in files)
    )


def prose_pin_files_at_ref(ref: str, dirs: list[str], repo_root: Path) -> set[str]:
    """Test files in `dirs` that hold a prose pin, read from the blobs at `ref`.

    Only the test sources come from `ref`. The helper modules that resolve
    loaders (conftest.py, sibling `*_helpers.py`, seeded helpers) are read from
    the working tree under `repo_root`.
    """
    return {
        display_path(path, repo_root)
        for path, source in read_reference(ref, dirs).sources.items()
        if any(
            row.shape == SHAPE_PROSE_PIN
            for row in classify_source(path, source, repo_root)
        )
    }


def churn_log(repo_root: Path, base_ref: str) -> str:
    log_args = ["log", base_ref, f"--since={CHURN_DAYS}.days", "--format=%x00%H"]
    log = run_git(repo_root, [*log_args, "--name-only"], GIT_BULK_TIMEOUT_SECONDS)
    if log.returncode != 0:
        raise AuditError(f"cannot read the git log of {base_ref}")
    return log.stdout


def run_pytest(
    pytest_args: list[str], pytest_targets: list[str], repo_root: Path
) -> str:
    """Run pytest over `pytest_targets` from `repo_root`; its stdout, or AuditError."""
    command = [sys.executable, "-m", "pytest", *pytest_args, *pytest_targets]
    result = run_command(command, repo_root, MEASURE_TIMEOUT_SECONDS)
    if result.returncode != 0:
        raise AuditError(f"{' '.join(command)} exited {result.returncode}")
    return result.stdout


def timed_run(pytest_targets: list[str], repo_root: Path) -> float:
    started = time.perf_counter()
    run_pytest(["-q"], pytest_targets, repo_root)
    return time.perf_counter() - started


def measure(heading: str, dirs: list[str], repo_root: Path) -> str:
    test_dirs = [display_path(Path(d).resolve(), repo_root) for d in dirs]
    pytest_targets = [*test_dirs, *(f"--ignore={path}" for path in DEFAULT_IGNORES)]
    base_ref = resolve_base_ref(repo_root)
    pins = {
        path
        for path in prose_pin_files_at_ref(base_ref, dirs, repo_root)
        if path not in DEFAULT_IGNORES
    }
    churn = count_churn(churn_log(repo_root, base_ref), pins, test_dirs)
    count = parse_collected_count(
        run_pytest(["--collect-only", "-q"], pytest_targets, repo_root)
    )
    times = [timed_run(pytest_targets, repo_root) for _ in range(MEASURE_RUNS)]
    return format_measurement_report(heading, count, times, churn)


# --- output ---------------------------------------------------------------


def format_table(header: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    widths = [
        max(len(cell) for cell in column) for column in zip(header, *rows, strict=True)
    ]
    lines = [
        "  ".join(
            cell.ljust(width) if index == 0 else cell.rjust(width)
            for index, (cell, width) in enumerate(zip(row, widths, strict=True))
        ).rstrip()
        for row in (header, *rows)
    ]
    return "".join(f"{line}\n" for line in lines)


def file_table(tests: list[AuditRow]) -> str:
    by_file: dict[str, list[AuditRow]] = defaultdict(list)
    for test in tests:
        by_file[test.path].append(test)
    rows = []
    for path in sorted(by_file):
        shapes = Counter(t.shape for t in by_file[path])
        unmarked = sum(1 for t in by_file[path] if not t.marked)
        rows.append((path, *(str(shapes[c]) for c in SHAPE_CHOICES), str(unmarked)))
    return format_table(("path", *SHAPE_CHOICES, "unmarked"), rows)


def deleted_lines(deleted: list[DeletedTest]) -> str:
    return "".join(f"{row.path}::{row.name}\n" for row in deleted)


def render(
    rows: list, key: str, text_view: Callable[[list], str], args: argparse.Namespace
) -> str:
    if args.count:
        return f"{len(rows)}\n"
    if args.format == FORMAT_TEXT:
        return text_view(rows)
    return json.dumps({key: [row.to_json() for row in rows]}, indent=2) + "\n"


def emit(stdout: str, errors: Iterable[str]) -> None:
    """The only place the audit writes to stdout or stderr."""
    for message in errors:
        print(f"{ERROR_PREFIX}{message}", file=sys.stderr)
    sys.stdout.write(stdout)


# --- CLI ------------------------------------------------------------------


class AuditParser(argparse.ArgumentParser):
    def error(self, message: str):
        raise AuditError(message)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = AuditParser(description="Classify tests by assert shape.")
    parser.add_argument(
        "--dir",
        action="append",
        default=[],
        dest="dirs",
        metavar="DIR",
        help="audit the test files under DIR; repeatable; skips fixtures directories",
    )
    parser.add_argument(
        "--glob",
        action="append",
        default=[],
        dest="globs",
        metavar="PATTERN",
        help="audit the test files matching PATTERN; repeatable; ** recurses",
    )
    parser.add_argument(
        "--class",
        choices=SHAPE_CHOICES,
        dest="only_shape",
        help="report only tests of this shape",
    )
    parser.add_argument(
        "--unmarked",
        action="store_true",
        help="leave out tests with a valid contract-pin marker",
    )
    parser.add_argument(
        "--count", action="store_true", help="print the number of rows, not the rows"
    )
    parser.add_argument(
        "--format",
        choices=(FORMAT_JSON, FORMAT_TEXT),
        default=FORMAT_JSON,
        help="report format: JSON rows, or a per-file table (default: json)",
    )
    parser.add_argument(
        "--allowlist",
        type=Path,
        default=DEFAULT_ALLOWLIST,
        help="JSON file of repeated test names that are accepted "
        "(default: scripts/test_audit_allowlist.json)",
    )
    parser.add_argument(
        "--deleted-since",
        dest="deleted_since",
        metavar="REF",
        help="list the tests in the --dir directories at REF that are gone now",
    )
    parser.add_argument(
        "--changed-since",
        dest="changed_since",
        metavar="REF",
        help="report only the tests that are new or changed since the merge-base "
        "of REF and HEAD, in the --dir directories; with --gate, REF can only "
        "be origin/main",
    )
    parser.add_argument(
        "--gate",
        action="store_true",
        help="--changed-since origin/main, then exit 1 and explain how to fix each "
        "changed unmarked prose pin and trivial-assert test; ignores "
        "--class/--unmarked",
    )
    parser.add_argument(
        "--measure",
        metavar="HEADING",
        help="print the markdown baseline report under HEADING; ignores the filter flags",
    )
    return parser.parse_args(argv)


def apply_gate_ref(args: argparse.Namespace) -> None:
    """Make `BASE_REF` the comparison ref of --gate; raise for any other --changed-since."""
    if not args.gate:
        return
    if args.changed_since not in (None, BASE_REF):
        raise AuditError(
            f"--gate compares against {BASE_REF}, so --changed-since "
            f"{args.changed_since} is not allowed"
        )
    args.changed_since = BASE_REF


def check_comparison_flags(args: argparse.Namespace) -> None:
    """Raise unless --deleted-since and --changed-since or --gate are used soundly."""
    since_flag = "--gate" if args.gate else "--changed-since"
    refs = {
        "--deleted-since": args.deleted_since,
        since_flag: args.changed_since,
    }
    given = [flag for flag, ref in refs.items() if ref is not None]
    if len(given) > 1:
        raise AuditError(f"{' and '.join(given)} cannot be combined")
    if given and args.globs and not args.dirs:
        raise AuditError(
            f"{given[0]} needs --dir: --glob alone names no directory to compare"
        )


def run_gate(changed: list[AuditRow]) -> str:
    """The all-clear line; raises GateFailure when a changed test is blocked."""
    findings = gate_findings(changed)
    if findings:
        raise GateFailure(*gate_messages(findings))
    return "test-shape gate: no new or changed unmarked prose pin or trivial assert\n"


def collect_tests(args: argparse.Namespace, dirs: list[str]) -> list[AuditRow]:
    """Audit rows of the in-scope tests; with --changed-since, only the new or changed."""
    marker_base_ref = resolve_marker_base_ref(REPO_ROOT)
    paths = discover_files(dirs, args.globs)
    if args.changed_since is None:
        return audit_files(paths, REPO_ROOT, marker_base_ref)
    in_scope = [path for path in paths if is_under_dirs_test_file(path, dirs)]
    return audit_changed_files(in_scope, args.changed_since, dirs, marker_base_ref)


def run(argv: list[str]) -> str:
    """The report for `argv` as stdout text; raises AuditError on bad input."""
    args = parse_args(argv)
    if args.measure is not None:
        return measure(args.measure, default_dirs(), REPO_ROOT)
    apply_gate_ref(args)
    check_comparison_flags(args)
    full_scope = not (args.dirs or args.globs or args.changed_since is not None)
    dirs = args.dirs if (args.dirs or args.globs) else default_dirs()
    check_dirs(dirs)
    tests = collect_tests(args, dirs)
    repeated = repeated_names(tests)
    check_allowlist(args.allowlist, repeated, full_scope)
    tests = flag_repeated(tests, repeated)
    if args.deleted_since is not None:
        reference = read_reference(args.deleted_since, dirs)
        deleted = deleted_tests(reference, tests, REPO_ROOT)
        return render(deleted, "deleted", deleted_lines, args)
    if args.gate:
        return run_gate(tests)
    selected = select_tests(tests, args.only_shape, args.unmarked)
    return render(selected, "tests", file_table, args)


def main(argv: list[str] | None = None) -> int:
    try:
        stdout = run(sys.argv[1:] if argv is None else argv)
    except GateFailure as failure:
        emit("", failure.args)
        return EXIT_FINDINGS
    except AuditError as error:
        emit("", error.args)
        return EXIT_USAGE
    emit(stdout, ())
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
