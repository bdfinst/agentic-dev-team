#!/usr/bin/env python3
"""test_audit.py: classify tests by the shape of their asserts.

A prose pin is a test whose every assert is a presence check on text read
from a markdown file. Every other test is classed "behavior".

Usage:
    python3 scripts/test_audit.py --dir tests/skills [--dir ...] [--glob PATTERN] [--count]

Stdout is deterministic JSON sorted by (path, line). Stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import glob
import json
import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

EXIT_USAGE = 2

CLASS_PROSE_PIN = "prose-pin"
CLASS_BEHAVIOR = "behavior"

MARKDOWN_SUFFIX = ".md"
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
# A call whose name contains one of these returns parsed data, not text.
PARSING_NAME_FRAGMENTS = ("parse", "loads", "fields", "json", "yaml")


@dataclass
class Scope:
    """Names known to hold markdown text or a markdown path."""

    text_names: set[str] = field(default_factory=set)
    path_names: set[str] = field(default_factory=set)
    loaders: set[str] = field(default_factory=set)

    def copy(self) -> Scope:
        return Scope(set(self.text_names), set(self.path_names), set(self.loaders))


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


def is_markdown_path(node: ast.AST, scope: Scope) -> bool:
    if isinstance(node, ast.Name) and node.id in scope.path_names:
        return True
    return any(is_markdown_literal(child) for child in ast.walk(node))


def is_markdown_read(node: ast.AST, scope: Scope) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "read_text"
        and is_markdown_path(node.func.value, scope)
    )


def callee_name(call: ast.Call) -> str:
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return call.func.id if isinstance(call.func, ast.Name) else ""


def is_loader_call(node: ast.AST, scope: Scope) -> bool:
    return isinstance(node, ast.Call) and callee_name(node) in scope.loaders


def is_parsing_call(call: ast.Call) -> bool:
    name = callee_name(call).lower()
    return any(fragment in name for fragment in PARSING_NAME_FRAGMENTS)


def is_text_derivation_call(node: ast.AST, scope: Scope) -> bool:
    """A call that carries markdown text through: `section(text)`, `text.strip()`."""
    if not isinstance(node, ast.Call) or is_parsing_call(node):
        return False
    inputs = [*node.args, *(kw.value for kw in node.keywords)]
    if isinstance(node.func, ast.Attribute):
        inputs.append(node.func.value)
    return any(is_markdown_text(item, scope) for item in inputs)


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
        or is_text_derivation_call(node, scope)
    )


# --- assert predicates ----------------------------------------------------


def is_literal_needle(node: ast.AST) -> bool:
    is_string = isinstance(node, ast.Constant) and isinstance(node.value, str)
    return is_string or isinstance(node, ast.JoinedStr)


def is_membership_presence(node: ast.AST, scope: Scope) -> bool:
    """`"lit" in text`, `"lit" not in text`, or the f-string forms."""
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], (ast.In, ast.NotIn))
        and is_literal_needle(node.left)
        and is_markdown_text(node.comparators[0], scope)
    )


def is_regex_presence(node: ast.AST, scope: Scope) -> bool:
    """`re.search|match|fullmatch(pattern, text)` on markdown text."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in REGEX_PRESENCE_FUNCTIONS
        and any(is_markdown_text(arg, scope) for arg in node.args)
    )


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


# --- scope building -------------------------------------------------------


def bound_names(target: ast.AST) -> list[str]:
    return [target.id] if isinstance(target, ast.Name) else []


def record_binding(names: list[str], value: ast.AST, scope: Scope) -> None:
    if is_markdown_text(value, scope):
        scope.text_names.update(names)
    elif is_markdown_path(value, scope):
        scope.path_names.update(names)


def walk_shallow(nodes: list[ast.AST]):
    """Every node under `nodes`, not descending into nested definitions."""
    pending = list(nodes)
    while pending:
        node = pending.pop()
        if isinstance(node, DEFINITION_NODES):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


def bindings_in(nodes: list[ast.AST]) -> list[ast.AST]:
    found = [
        node
        for node in walk_shallow(nodes)
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.For))
    ]
    return sorted(found, key=lambda n: (n.lineno, n.col_offset))


def apply_binding(node: ast.AST, scope: Scope) -> None:
    if isinstance(node, ast.Assign):
        names = [n for target in node.targets for n in bound_names(target)]
        record_binding(names, node.value, scope)
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        record_binding(bound_names(node.target), node.value, scope)
    elif isinstance(node, ast.For):
        names = bound_names(node.target)
        if is_markdown_path(node.iter, scope):
            scope.path_names.update(names)


def build_scope(nodes: list[ast.AST], base: Scope) -> Scope:
    scope = base.copy()
    for node in bindings_in(nodes):
        apply_binding(node, scope)
    return scope


# --- test discovery and classification ------------------------------------


def is_test_function(node: ast.AST) -> bool:
    return isinstance(node, FUNCTION_NODES) and node.name.startswith("test_")


def iter_test_functions(tree: ast.Module):
    for node in tree.body:
        if is_test_function(node):
            yield node
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            yield from (n for n in node.body if is_test_function(n))


def collect_asserts(func: ast.AST) -> list[ast.Assert]:
    """Assert statements in `func`, not descending into nested definitions."""
    return [n for n in walk_shallow(func.body) if isinstance(n, ast.Assert)]


def parameter_names(func: ast.AST) -> list[str]:
    args = func.args
    return [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]


def function_scope(func: ast.AST, module_scope: Scope) -> Scope:
    """Module scope plus fixture parameters that resolve to a loader."""
    base = module_scope.copy()
    base.text_names.update(
        name for name in parameter_names(func) if name in module_scope.loaders
    )
    return build_scope(func.body, base)


def is_prose_pin(func: ast.AST, module_scope: Scope) -> bool:
    asserts = collect_asserts(func)
    scope = function_scope(func, module_scope)
    return bool(asserts) and all(is_presence_check(a.test, scope) for a in asserts)


# --- loader helpers -------------------------------------------------------


def returns_markdown_text(func: ast.AST, module_scope: Scope) -> bool:
    scope = build_scope(func.body, module_scope)
    return any(
        isinstance(node, (ast.Return, ast.Yield))
        and node.value is not None
        and is_markdown_text(node.value, scope)
        for node in walk_shallow(func.body)
    )


def find_loaders(tree: ast.Module, known: set[str]) -> set[str]:
    """Names of functions that return markdown text, resolved to a fixpoint."""
    functions = [
        n
        for n in tree.body
        if isinstance(n, FUNCTION_NODES) and not is_test_function(n)
    ]
    loaders = set(known)
    while True:
        scope = build_scope(tree.body, Scope(loaders=loaders))
        found = {
            f.name
            for f in functions
            if f.name not in loaders and returns_markdown_text(f, scope)
        }
        if not found:
            return loaders
        loaders |= found


def imported_module_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


@cache
def seeded_module_path(name: str) -> Path | None:
    return next(iter(sorted((REPO_ROOT / "tests").rglob(f"{name}.py"))), None)


@cache
def file_loaders(path: Path) -> frozenset[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return frozenset()
    return frozenset(find_loaders(tree, set()))


def helper_files(path: Path, tree: ast.Module) -> list[Path]:
    """The test's conftest.py, sibling *_helpers.py files, and seeded modules."""
    candidates = [
        path.parent / CONFTEST_NAME,
        *path.parent.glob(SIBLING_HELPER_PATTERN),
    ]
    imported = imported_module_names(tree)
    candidates += [
        seeded_module_path(m) for m in SEEDED_HELPER_MODULES if m in imported
    ]
    return sorted({c for c in candidates if c and c.is_file() and c != path})


def module_scope_for(path: Path, tree: ast.Module) -> Scope:
    known = {
        name for helper in helper_files(path, tree) for name in file_loaders(helper)
    }
    loaders = find_loaders(tree, known)
    return build_scope(tree.body, Scope(loaders=loaders))


def classify(func: ast.AST, module_scope: Scope) -> str:
    return CLASS_PROSE_PIN if is_prose_pin(func, module_scope) else CLASS_BEHAVIOR


def audit_source(path: Path, source: str) -> list[dict]:
    tree = ast.parse(source, filename=str(path))
    module_scope = module_scope_for(path, tree)
    shown = display_path(path)
    return [
        {
            "path": shown,
            "name": func.name,
            "line": func.lineno,
            "class": classify(func, module_scope),
            "repeated_name": False,
            "marked": False,
            "marker_error": None,
        }
        for func in iter_test_functions(tree)
    ]


# --- file discovery and CLI -----------------------------------------------


def display_path(path: Path) -> str:
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def is_excluded(relative: Path) -> bool:
    return EXCLUDED_COMPONENT in relative.parts


def walk_test_files(root: Path) -> set[Path]:
    """Test files under `root`, skipping any path with a `fixtures` component."""
    return {
        p.resolve()
        for pattern in TEST_FILE_PATTERNS
        for p in root.rglob(pattern)
        if not is_excluded(p.relative_to(root))
    }


def discover_files(dirs: list[str], globs: list[str]) -> list[Path]:
    found: set[Path] = set()
    for directory in dirs:
        found |= walk_test_files(Path(directory))
    for pattern in globs:
        found |= {Path(m).resolve() for m in glob.glob(pattern, recursive=True)}
    return sorted(found)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Classify tests by assert shape.")
    parser.add_argument("--dir", action="append", default=[], dest="dirs")
    parser.add_argument("--glob", action="append", default=[], dest="globs")
    parser.add_argument("--count", action="store_true")
    return parser.parse_args(argv)


def audit_file(path: Path) -> list[dict]:
    return audit_source(path, path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    tests: list[dict] = []
    for path in discover_files(args.dirs, args.globs):
        try:
            tests.extend(audit_file(path))
        except (SyntaxError, UnicodeDecodeError) as error:
            print(
                f"test_audit: cannot parse {display_path(path)}: {error}",
                file=sys.stderr,
            )
            return EXIT_USAGE
    tests.sort(key=lambda t: (t["path"], t["line"]))
    if args.count:
        print(len(tests))
    else:
        print(json.dumps({"tests": tests}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
