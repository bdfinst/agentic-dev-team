#!/usr/bin/env python3
"""test_audit.py: classify tests by the shape of their asserts.

A prose pin is a test whose every assert is a presence check on text read
from a markdown file. A trivial-assert test has only `callable(x)`,
`isinstance(x, T)`, or `x is not None` asserts. Every other test is classed
"behavior". Precedence: prose-pin > trivial-assert > behavior.

A test with a `# contract-pin: <category>: <detail>` comment on the line above
its `def` (or first decorator) is `marked` when the category is valid and the
detail is not empty. `fix:<sha>` needs a `fix` commit that is an ancestor of
origin/main; otherwise `marker_error` says why.

A test name defined in 3 or more audited modules gets `repeated_name: true`.
The allowlist (scripts/test_audit_allowlist.json) names repeated tests that
are accepted; it must hold exact names with a reason, and exits 2 otherwise.

Usage:
    python3 scripts/test_audit.py --dir tests/skills [--dir ...] [--glob PATTERN]
        [--count] [--allowlist PATH]

Stdout is deterministic JSON sorted by (path, line). Stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import glob
import json
import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

EXIT_USAGE = 2

CLASS_PROSE_PIN = "prose-pin"
CLASS_TRIVIAL = "trivial-assert"
CLASS_BEHAVIOR = "behavior"

REPEATED_NAME_MIN_MODULES = 3
DEFAULT_ALLOWLIST = REPO_ROOT / "scripts" / "test_audit_allowlist.json"
GLOB_CHARACTERS = frozenset("*?[]")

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
TRIVIAL_CALL_ARITY = {"callable": 1, "isinstance": 2}
ASSERT_HELPER_PREFIX = "assert_"
RAISES_NAME = "raises"
# A call whose name contains one of these returns parsed data, not text.
PARSING_NAME_FRAGMENTS = ("parse", "loads", "fields", "json", "yaml")

MARKER_PATTERN = re.compile(r"^#\s*contract-pin:(.*)$")
FIX_CATEGORY = "fix"
STRUCTURAL_CATEGORIES = frozenset(
    {"frontmatter", "allowed-tools", "path", "command", "schema-field", "anchor"}
)
SHA_PATTERN = re.compile(r"^[0-9a-f]{7,40}$")
FIX_SUBJECT_PATTERN = re.compile(r"^fix(\([^)]*\))?!?: ")
FIX_BASE_REF = "origin/main"
GIT_TIMEOUT_SECONDS = 10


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


def calls_in(func: ast.AST) -> list[str]:
    return [callee_name(n) for n in ast.walk(func) if isinstance(n, ast.Call)]


def uses_behavior_helper(func: ast.AST) -> bool:
    """A `pytest.raises`, `mock.assert_*`, or `assert_*` helper call."""
    return any(
        name == RAISES_NAME or name.startswith(ASSERT_HELPER_PREFIX)
        for name in calls_in(func)
    )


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


def is_trivial_assert(func: ast.AST, module_scope: Scope) -> bool:
    asserts = collect_asserts(func)
    return (
        bool(asserts)
        and all(is_trivial_check(a.test) for a in asserts)
        and not uses_behavior_helper(func)
    )


# Checked top to bottom; the first match wins, no match is behavior.
CLASSIFIERS: tuple[tuple[str, Callable[[ast.AST, Scope], bool]], ...] = (
    (CLASS_PROSE_PIN, is_prose_pin),
    (CLASS_TRIVIAL, is_trivial_assert),
)


def classify(func: ast.AST, module_scope: Scope) -> str:
    return next(
        (name for name, matches in CLASSIFIERS if matches(func, module_scope)),
        CLASS_BEHAVIOR,
    )


# --- contract-pin markers -------------------------------------------------


def run_git(repo_dir: Path, args: list[str]) -> subprocess.CompletedProcess | None:
    """Run git in `repo_dir`; None when git is missing or times out."""
    try:
        return subprocess.run(
            ["git", *args],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            check=False,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def git_succeeded(result: subprocess.CompletedProcess | None) -> bool:
    return result is not None and result.returncode == 0


@cache
def fix_commit_error(repo_dir: Path, sha: str) -> str | None:
    """Why `sha` is not a valid fix commit on origin/main; None when it is."""
    if not SHA_PATTERN.match(sha):
        return f"fix sha {sha!r} is not 7 to 40 lowercase hex characters"
    shown = run_git(repo_dir, ["show", "-s", "--format=%s", sha])
    if not git_succeeded(shown):
        return f"fix commit {sha} not found"
    if not FIX_SUBJECT_PATTERN.match(shown.stdout.strip()):
        return f"fix commit {sha} subject does not start with fix"
    ancestry = run_git(repo_dir, ["merge-base", "--is-ancestor", sha, FIX_BASE_REF])
    if not git_succeeded(ancestry):
        return f"fix commit {sha} is not an ancestor of {FIX_BASE_REF}"
    return None


def marker_comment(func: ast.AST, lines: list[str]) -> str | None:
    """The `# contract-pin:` payload on the line above the def or decorator."""
    first_line = min([func.lineno, *(d.lineno for d in func.decorator_list)])
    if first_line < 2:
        return None
    match = MARKER_PATTERN.match(lines[first_line - 2].strip())
    return match.group(1).strip() if match else None


def marker_error(payload: str, repo_dir: Path) -> str | None:
    """Why the marker payload is invalid; None when the marker is valid."""
    category, _, detail = payload.partition(":")
    category, detail = category.strip(), detail.strip()
    if not category:
        return "marker has no category"
    if category != FIX_CATEGORY and category not in STRUCTURAL_CATEGORIES:
        return f"unknown marker category {category!r}"
    if not detail:
        return f"marker category {category!r} has no detail"
    return fix_commit_error(repo_dir, detail) if category == FIX_CATEGORY else None


def marker_fields(func: ast.AST, lines: list[str], repo_dir: Path) -> dict:
    payload = marker_comment(func, lines)
    if payload is None:
        return {"marked": False, "marker_error": None}
    error = marker_error(payload, repo_dir)
    return {"marked": error is None, "marker_error": error}


def audit_source(path: Path, source: str) -> list[dict]:
    tree = ast.parse(source, filename=str(path))
    module_scope = module_scope_for(path, tree)
    shown = display_path(path)
    lines = source.splitlines()
    return [
        {
            "path": shown,
            "name": func.name,
            "line": func.lineno,
            "class": classify(func, module_scope),
            "repeated_name": False,
            **marker_fields(func, lines, path.parent),
        }
        for func in iter_test_functions(tree)
    ]


# --- repeated names and the allowlist ------------------------------------


def repeated_names(tests: list[dict]) -> set[str]:
    """Test names defined in `REPEATED_NAME_MIN_MODULES` or more modules."""
    modules_by_name: dict[str, set[str]] = defaultdict(set)
    for test in tests:
        modules_by_name[test["name"]].add(test["path"])
    return {
        name
        for name, modules in modules_by_name.items()
        if len(modules) >= REPEATED_NAME_MIN_MODULES
    }


def flag_repeated_names(tests: list[dict]) -> set[str]:
    repeated = repeated_names(tests)
    for test in tests:
        test["repeated_name"] = test["name"] in repeated
    return repeated


class AllowlistError(Exception):
    """The allowlist file is unreadable or has the wrong shape."""


def load_allowlist(path: Path) -> list[dict]:
    """The `entries` list of the allowlist file; raises AllowlistError."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AllowlistError(f"cannot read allowlist {path}: {error}") from error
    entries = document.get("entries") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise AllowlistError(f'allowlist {path}: expected {{"entries": [...]}}')
    for index, entry in enumerate(entries):
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("name"), str)
            and isinstance(entry.get("reason"), str)
        ):
            raise AllowlistError(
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
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST)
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
    repeated = flag_repeated_names(tests)
    try:
        entries = load_allowlist(args.allowlist)
    except AllowlistError as error:
        print(f"test_audit: {error}", file=sys.stderr)
        return EXIT_USAGE
    errors = allowlist_errors(entries, repeated, full_scope=not args.dirs)
    if errors:
        for message in errors:
            print(f"test_audit: {message}", file=sys.stderr)
        return EXIT_USAGE
    if args.count:
        print(len(tests))
    else:
        print(json.dumps({"tests": tests}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
