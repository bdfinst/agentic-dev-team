"""Find the places in a Python seed where a code mutation can apply.

A site is a character span in the seed text. Sites come from the parse tree, not
from a text search, so an operator inside a comment, a docstring or a string
literal is never one. Every function here is pure: the same text gives the same
sites, in source order. This module only finds sites; `_edit` changes them.
"""

from __future__ import annotations

import ast
import builtins
import re
import tokenize
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass

# A line ends at `\n`, `\r\n` or a lone `\r`, which is how `ast` counts lines.
_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")

# The comparison operator tokens a site finder can look for, by AST class, so a
# token and its node type cannot disagree.
COMPARISON_TOKENS: dict[type, str] = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
}


@dataclass(frozen=True)
class Site:
    """The span `text[start:end]`, which begins on 1-based `line`."""

    line: int
    start: int
    end: int


class SourceIndex:
    """Maps a parse-tree node to its character span in `text`, built once.

    `ast` counts columns in UTF-8 bytes, so a line with a non-ASCII character
    before a node gives a column that is not a character offset into `text`.
    """

    def __init__(self, text: str) -> None:
        self.lines = _LINE.findall(text)
        self._starts = [0]
        for line in self.lines:
            self._starts.append(self._starts[-1] + len(line))

    def span(self, node: ast.expr) -> tuple[int, int]:
        """The `(start, end)` character offsets of `node`, parentheses excluded."""
        return (
            self._from_bytes(node.lineno, node.col_offset),
            self._from_bytes(node.end_lineno, node.end_col_offset),
        )

    def offset(self, line: int, column: int) -> int:
        """The character offset of a 1-based `line` and 0-based character `column`."""
        return self._starts[line - 1] + column

    def line_of(self, offset: int) -> int:
        """The 1-based line that holds the character at `offset`."""
        return bisect_right(self._starts, offset)

    def _from_bytes(self, line: int, byte_column: int) -> int:
        prefix = self.lines[line - 1].encode("utf-8")[:byte_column]
        return self.offset(line, len(prefix.decode("utf-8")))


def parse_or_none(text: str) -> ast.Module | None:
    """The parse tree of `text`, or None when it does not parse.

    A syntax error, a null byte and nesting deeper than the recursion limit all
    mean the same to a site finder: the text has no site.
    """
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None


def fstring_interior(root: ast.AST) -> set[int]:
    """The `id` of every node inside an f-string under `root`, the f-string itself aside."""
    return {
        id(inner)
        for joined in ast.walk(root)
        if isinstance(joined, ast.JoinedStr)
        for inner in ast.walk(joined)
        if inner is not joined
    }


def statement_blocks(
    root: ast.AST, fields: tuple[str, ...] = ("body", "orelse", "finalbody")
) -> Iterator[list[ast.stmt]]:
    """Every statement list under `root` that sits in one of the node `fields`."""
    for node in ast.walk(root):
        for field in fields:
            block = getattr(node, field, None)
            if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
                yield block


def line_of(text: str, fragment: str) -> int:
    """The 1-based line where `fragment` first occurs in `text`; line 1 if it does not."""
    return SourceIndex(text).line_of(max(text.find(fragment), 0))


_ALWAYS_DEFINED = frozenset(
    {"__file__", "__name__", "__doc__", "__spec__", "__package__", "__class__"}
)


def undefined_names(text: str) -> set[str]:
    """Names `text` reads that nothing in it binds and Python does not define.

    A name counts as bound when any statement of the file binds it, in any scope,
    so this finds a name that is missing from the whole file, such as a helper
    that was inlined without its import. It does not find a name read outside
    the scope that binds it. A text that does not parse, or that has a star
    import, has none.
    """
    tree = parse_or_none(text)
    if tree is None:
        return set()
    bound = set(dir(builtins)) | _ALWAYS_DEFINED
    read: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            (read if isinstance(node.ctx, ast.Load) else bound).add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            bound.add(node.name)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            if any(alias.name == "*" for alias in node.names):
                return set()
            bound.update(
                (alias.asname or alias.name).split(".")[0] for alias in node.names
            )
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar):
            bound.add(getattr(node, "name", None) or "")
        elif isinstance(node, ast.MatchMapping):
            bound.add(node.rest or "")
        elif isinstance(node, ast.Global | ast.Nonlocal):
            bound.update(node.names)
    return read - bound


def scope_at(tree: ast.Module, line: int) -> str | None:
    """The name of the innermost function or class that holds the 1-based `line`, if any."""
    holding = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and node.lineno <= line <= (node.end_lineno or node.lineno)
    ]
    return max(holding, key=lambda node: node.lineno).name if holding else None


def names_around(text: str, offset: int) -> list[str]:
    """The function that holds `offset`, then the identifiers of the comparison around it.

    These are the words a report of a changed comparison quotes: the function it
    sits in and the operands it compares. A text that does not parse has none.
    """
    tree = parse_or_none(text)
    if tree is None:
        return []
    index = SourceIndex(text)
    function = scope_at(tree, index.line_of(offset))
    compares = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Compare)
        and index.span(node)[0] <= offset < index.span(node)[1]
    ]
    names = [function] if function else []
    if compares:
        innermost = min(
            compares, key=lambda node: index.span(node)[1] - index.span(node)[0]
        )
        for node in ast.walk(innermost):
            if isinstance(node, ast.Name):
                names.append(node.id)
            elif isinstance(node, ast.Attribute):
                names.append(node.attr)
    return names


def comparison_operator_sites(text: str, ast_type: type) -> list[Site]:
    """Every operator token that is an `ast_type` comparison of a `Compare` expression.

    `a < b < c` has two comparisons, so it yields two `<` sites for `ast.Lt`.
    A comparison inside an f-string is never a site: Python 3.12 and later
    tokenize an f-string into parts and earlier versions keep it as one string,
    so excluding it on every version keeps site numbers the same on all of them.
    A text that does not parse has no sites.
    """
    token = COMPARISON_TOKENS[ast_type]
    tree = parse_or_none(text)
    if tree is None:
        return []
    index = SourceIndex(text)
    offsets = _operator_offsets(index, token)
    in_fstring = fstring_interior(tree)
    sites = []
    for compare in ast.walk(tree):
        if isinstance(compare, ast.Compare) and id(compare) not in in_fstring:
            sites.extend(_compare_sites(index, offsets, compare, ast_type, token))
    return sorted(sites, key=lambda site: site.start)


def _operator_offsets(index: SourceIndex, token: str) -> list[int]:
    """The sorted character offsets of every `token` operator in the text."""
    remaining = iter(index.lines)
    return sorted(
        index.offset(*found.start)
        for found in tokenize.generate_tokens(lambda: next(remaining, ""))
        if found.type == tokenize.OP and found.string == token
    )


def _compare_sites(
    index: SourceIndex,
    offsets: list[int],
    compare: ast.Compare,
    ast_type: type,
    token: str,
) -> list[Site]:
    """The `token` tokens that sit between the operands of `compare`'s `ast_type` ops."""
    operands = [compare.left, *compare.comparators]
    sites = []
    for position, operator in enumerate(compare.ops):
        if not isinstance(operator, ast_type):
            continue
        gap_start = index.span(operands[position])[1]
        gap_end = index.span(operands[position + 1])[0]
        for start in offsets[
            bisect_left(offsets, gap_start) : bisect_left(offsets, gap_end)
        ]:
            sites.append(Site(index.line_of(start), start, start + len(token)))
    return sites
