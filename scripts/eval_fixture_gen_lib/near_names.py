"""Which names a `near` label may keep: only those that identify the planted site.

A name credits a report that quotes it, so a name that also appears in another
function credits a report about that other function. `identifying_names` keeps a
name only when, in the mutant's files, it occurs nowhere outside the site's scope:
the function that holds the changed lines, or for a module-level or import site
the statement that holds them. The function's own name is kept, because callers
mention it. When another function of the mutant's files shares that name, only the
class-qualified form (`Bank.add`) is kept. A dunder's or a builtin's name
(`__init__`, `open`) is kept qualified too, and a bare dunder only when no other
function has it. `self`, `cls`, numbers and builtins never identify anything. A name that is one ordinary lowercase word, such as `release`, is also
a word of prose, so it is kept only in its code forms: `` `release` ``,
`release(` and `.release`.
"""

from __future__ import annotations

import ast
import builtins
import difflib
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from eval_graders.finding_ids import name_pattern

ORDINARY_WORD = re.compile(r"[a-z]+")
_NEVER = {"self", "cls"}


@dataclass(frozen=True)
class Scope:
    """Lines `first` to `last` of the file `path`, in the mutant's numbering."""

    path: str
    first: int
    last: int


def identifying_names(
    names: tuple[str, ...],
    exact: tuple[str, ...],
    seed: dict[str, str],
    mutant: dict[str, str],
    extra: tuple[tuple, ...] = (),
) -> tuple[str, ...]:
    """The `names` that identify the site, the site's function names, then the `exact` names, each in its stored forms.

    `extra` are the seed lines `(file, line, ...)` of further correct places: their
    scopes count as the site's, so a name that only the other module of a circular
    import holds still identifies it.
    """
    scopes, own = site_scopes(seed, mutant, extra)
    carriers = _carriers(mutant)
    bare = {name for name in own if "." not in name}
    qualified = {
        name
        for name in own - bare
        if _never_kept(name.rpartition(".")[2]) or carriers[name.rpartition(".")[2]] > 1
    }
    own = {name for name in bare if carriers[name] <= 1}
    lines = {path: _line_starts(text) for path, text in mutant.items()}
    wanted = [
        name for name in names if name in own or _only_in(name, mutant, lines, scopes)
    ]
    wanted += sorted(own)
    wanted += exact
    forms = [form for name in wanted for form in _forms(name)]
    forms += sorted(qualified)
    forms += [name for name in sorted(own) if _is_dunder(name)]
    return tuple(dict.fromkeys(forms))


def _is_dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__")


def _carriers(mutant: dict[str, str]) -> Counter[str]:
    """How many functions of the mutant's files carry each name."""
    return Counter(
        function.name
        for path, text in mutant.items()
        if path.endswith(".py")
        for function in _functions(text)
    )


def _functions(text: str) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    return [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
    ]


def _never_kept(name: str) -> bool:
    return (
        name in _NEVER
        or name.isdigit()
        or _is_dunder(name)
        or name in dir(builtins)
        or not name
    )


def _forms(name: str) -> tuple[str, ...]:
    if _never_kept(name):
        return ()
    if ORDINARY_WORD.fullmatch(name):
        return (f"`{name}`", f"{name}(", f".{name}")
    return (name,)


def _only_in(
    form: str,
    mutant: dict[str, str],
    lines: dict[str, list[int]],
    scopes: list[Scope],
) -> bool:
    pattern = name_pattern(form)
    for path, text in mutant.items():
        for found in pattern.finditer(text):
            line = _line_of(lines[path], found.start())
            if not any(s.path == path and s.first <= line <= s.last for s in scopes):
                return False
    return True


def _line_starts(text: str) -> list[int]:
    starts = [0]
    for found in re.finditer("\n", text):
        starts.append(found.end())
    return starts


def _line_of(starts: list[int], offset: int) -> int:
    low, high = 0, len(starts)
    while low < high - 1:
        middle = (low + high) // 2
        if starts[middle] <= offset:
            low = middle
        else:
            high = middle
    return low + 1


def site_scopes(
    seed: dict[str, str], mutant: dict[str, str], extra: tuple[tuple, ...] = ()
) -> tuple[list[Scope], set[str]]:
    """The scopes of the changed lines and of the extra places, and the names of their functions.

    A method gives its bare name and its class-qualified one.
    """
    scopes: list[Scope] = []
    own: set[str] = set()
    for path in sorted(mutant):
        before, after = seed.get(path, ""), mutant[path]
        if before == after:
            continue
        for tag, first, last, new_first, new_last in opcodes(before, after):
            if tag == "equal":
                continue
            scopes.append(Scope(path, new_first + 1, max(new_last, new_first + 1)))
            probe = (
                [*range(first + 1, last + 1)]
                if last > first
                else [max(first, 1), first + 1]
            )
            found = _scopes_of(path, before, after, probe)
            scopes += found[0]
            own |= found[1]
    for path, line, *_ in extra:
        before, after = seed.get(path, ""), mutant.get(path, "")
        where = moved(before, after, line)
        scopes.append(Scope(path, where, where))
        found = _scopes_of(path, before, after, [line])
        scopes += found[0]
        own |= found[1]
    return scopes, own


def _scopes_of(
    path: str, before: str, after: str, lines: list[int]
) -> tuple[list[Scope], set[str]]:
    """The function (or statement) of the seed around each of `lines`, in the mutant's numbering."""
    if not path.endswith(".py"):
        return [], set()
    try:
        tree = ast.parse(before)
    except (SyntaxError, ValueError):
        return [], set()
    scopes: list[Scope] = []
    own: set[str] = set()
    for line in lines:
        node = _innermost(tree, line)
        if node is None:
            continue
        first = min(
            [node.lineno, *(d.lineno for d in getattr(node, "decorator_list", ()))]
        )
        scopes.append(
            Scope(
                path,
                moved(before, after, first),
                max(moved(before, after, node.end_lineno), moved(before, after, line)),
            )
        )
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            own.add(node.name)
            owner = _class_of(tree, node)
            if owner:
                own.add(f"{owner}.{node.name}")
    return scopes, own | _renamed(before, after)


def _class_of(tree: ast.Module, function: ast.AST) -> str | None:
    """The name of the class whose body directly holds `function`."""
    return next(
        (
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and function in node.body
        ),
        None,
    )


def _renamed(before: str, after: str) -> set[str]:
    """Function names the mutant added: a renamed function's new name is its own."""
    try:
        old = {
            n.name
            for n in ast.walk(ast.parse(before))
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        new = {
            n.name
            for n in ast.walk(ast.parse(after))
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        }
    except (SyntaxError, ValueError):
        return set()
    return new - old


def _innermost(tree: ast.Module, line: int) -> ast.stmt | None:
    """The innermost function holding `line`, else the module or class level statement that does."""
    function: ast.stmt | None = None
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.lineno <= line <= node.end_lineno
            and (function is None or node.lineno >= function.lineno)
        ):
            function = node
    if function is not None:
        return function
    body: list[ast.stmt] = tree.body
    found: ast.stmt | None = None
    while True:
        hit = next((s for s in body if s.lineno <= line <= s.end_lineno), None)
        if hit is None:
            return found
        found = hit
        if not isinstance(hit, ast.ClassDef):
            return found
        body = hit.body


@lru_cache(maxsize=32)
def opcodes(before: str, after: str) -> tuple[tuple[str, int, int, int, int], ...]:
    """The line-level edit script from `before` to `after`."""
    return tuple(
        difflib.SequenceMatcher(
            None, before.splitlines(), after.splitlines(), autojunk=False
        ).get_opcodes()
    )


def moved(before: str, after: str, line: int) -> int:
    """Where the seed's `line` is in `after`; a line the edit replaced maps to the edit's start."""
    for tag, first, last, new_first, new_last in opcodes(before, after):
        if first < line <= last:
            if tag == "equal":
                return new_first + (line - first)
            return min(new_first + 1, max(new_last, 1))
    return line
