"""plugins/dev-team/scripts/lib/tier_signals/path_patterns.py — gitignore-style path matching.

Shared by the signals that match a path against CODEOWNERS or `REVIEW-CONTEXT.md`
patterns. This module exposes no `SIGNALS`, so `escalate_tier.py` does not load it
as a signal module.
"""

from __future__ import annotations


def normalize_path(path: str) -> str:
    """`path` without a leading `./`."""
    return path.removeprefix("./")


def match_path_patterns(patterns: list[str], path: str) -> bool:
    """True when any gitignore-style pattern matches `path` or one of its parent directories.

    A leading or inner `/` anchors the pattern to the repository root; otherwise it
    matches a file or directory name at any depth. A trailing `/` matches directories
    only. `*` and `?` stay within one path segment; `**` crosses segments.
    """
    parts = normalize_path(path).strip("/").split("/")
    return any(_matches(pattern, parts) for pattern in patterns)


def _matches(pattern: str, parts: list[str]) -> bool:
    dir_only = pattern.endswith("/")
    body = pattern.strip("/")
    if not body:
        return False
    anchored = "/" in pattern.rstrip("/")
    tokens = _glob_tokens(body)
    for depth in range(1, len(parts) + 1):
        if dir_only and depth == len(parts):
            break
        candidate = "/".join(parts[:depth]) if anchored else parts[depth - 1]
        if _glob_fullmatch(tokens, candidate):
            return True
    return False


_STAR = "*"  # any run of characters within a segment
_ANY = "?"  # one character within a segment
_DEEP = "**"  # any run of characters, `/` included
_DEEP_SLASH = "**/"  # zero or more whole segments
_SKIPPABLE = (_STAR, _DEEP, _DEEP_SLASH)


def _glob_tokens(glob: str) -> list[str]:
    """Tokens of a glob: a literal character, or one of `_STAR`, `_ANY`, `_DEEP`, `_DEEP_SLASH`.

    `?` is its own token, `_ANY`, so no literal token is `?` or `*`. A run of two
    or more `*` is one `**`, so a stack of stars adds no tokens.
    """
    tokens = []
    i = 0
    while i < len(glob):
        char = glob[i]
        if char == "*":
            end = i
            while end < len(glob) and glob[end] == "*":
                end += 1
            if end - i == 1:
                tokens.append(_STAR)
            elif glob.startswith("/", end):
                tokens.append(_DEEP_SLASH)
                end += 1
            else:
                tokens.append(_DEEP)
            i = end
        else:
            tokens.append(char)
            i += 1
    return tokens


def _skip_empty(tokens: list[str], states: set[int]) -> set[int]:
    """`states` plus the position after each skippable token a state sits on."""
    for i in sorted(states):
        if i < len(tokens) and tokens[i] in _SKIPPABLE:
            states.add(i + 1)
    return states


def _consume(token: str, position: int, char: str) -> tuple[int, ...]:
    """Token positions live after the token at `position` consumes `char`."""
    if token == _STAR:
        return () if char == "/" else (position,)
    if token == _DEEP:
        return (position,)
    if token == _DEEP_SLASH:
        return (position, position + 1) if char == "/" else (position,)
    if token == _ANY:
        return () if char == "/" else (position + 1,)
    return (position + 1,) if token == char else ()


def _glob_fullmatch(tokens: list[str], text: str) -> bool:
    """Match `text` against `tokens` by tracking every live token position.

    This costs `len(text) * len(tokens)` at worst, so a pattern with many `*`
    cannot cause the exponential backtracking a regular expression would.
    """
    states = _skip_empty(tokens, {0})
    for char in text:
        following = {
            next_position
            for position in states
            if position < len(tokens)
            for next_position in _consume(tokens[position], position, char)
        }
        if not following:
            return False
        states = _skip_empty(tokens, following)
    return len(tokens) in states
