"""Find the places in a Python seed where a code mutation can apply.

A site is a character span in the seed text. Sites come from the parse tree, not
from a text search, so an operator inside a comment, a docstring or a string
literal is never one. Every function here is pure: the same text gives the same
sites, in source order.
"""

from __future__ import annotations

import ast
import difflib
import io
import tokenize
from dataclasses import dataclass

from ..core import MutationError


@dataclass(frozen=True)
class Site:
    """The span `text[start:end]`, which begins on 1-based `line`."""

    line: int
    start: int
    end: int


def comparison_operator_sites(text: str, operator: str, node: type) -> list[Site]:
    """Every `operator` token that is the `node` comparison of a `Compare` expression.

    `a < b < c` has two comparisons, so it yields two `<` sites when `node` is
    `ast.Lt`. A text that does not parse has no sites.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = io.StringIO(text).readlines()
    line_starts = _line_starts(lines)
    tokens = [
        token
        for token in tokenize.generate_tokens(io.StringIO(text).readline)
        if token.type == tokenize.OP and token.string == operator
    ]
    sites = []
    for compare in (n for n in ast.walk(tree) if isinstance(n, ast.Compare)):
        operands = [compare.left, *compare.comparators]
        for position, comparison in enumerate(compare.ops):
            if not isinstance(comparison, node):
                continue
            gap_start = _offset(lines, line_starts, operands[position], end=True)
            gap_end = _offset(lines, line_starts, operands[position + 1], end=False)
            for token in tokens:
                start = line_starts[token.start[0] - 1] + token.start[1]
                if gap_start <= start < gap_end:
                    sites.append(Site(token.start[0], start, start + len(operator)))
    return sorted(sites, key=lambda site: site.start)


def replace_site(text: str, site: Site, replacement: str) -> str:
    return text[: site.start] + replacement + text[site.end :]


def require_one_hunk(path: str, seed_text: str, mutant_text: str) -> None:
    """Raise unless the mutant differs from the seed in exactly one contiguous hunk."""
    matcher = difflib.SequenceMatcher(
        None, seed_text.splitlines(keepends=True), mutant_text.splitlines(keepends=True)
    )
    hunks = sum(1 for tag, *_ in matcher.get_opcodes() if tag != "equal")
    if hunks != 1:
        raise MutationError(
            f"{path}: the mutant differs from the seed in {hunks} hunks, not one"
        )


def _line_starts(lines: list[str]) -> list[int]:
    starts, position = [], 0
    for line in lines:
        starts.append(position)
        position += len(line)
    return starts


def _offset(
    lines: list[str], line_starts: list[int], node: ast.expr, *, end: bool
) -> int:
    """The character offset of a node's start or end; `ast` counts UTF-8 bytes."""
    line = (node.end_lineno if end else node.lineno) - 1
    column = node.end_col_offset if end else node.col_offset
    prefix = lines[line].encode("utf-8")[:column]
    return line_starts[line] + len(prefix.decode("utf-8"))
