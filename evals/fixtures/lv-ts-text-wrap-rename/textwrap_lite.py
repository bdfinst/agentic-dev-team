"""Small text helpers: word wrapping, truncation, title case and word counts."""

from pathlib import Path

STANDARD_LINE_WIDTH = 20
ELLIPSIS = "..."
SMALL_WORDS = frozenset({"a", "an", "and", "of", "the", "to"})


def wrap(text: str, width: int = STANDARD_LINE_WIDTH) -> list[str]:
    if width < 1:
        raise ValueError("width must be at least 1")
    lines: list[str] = []
    current = ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def truncate(text: str, limit: int) -> str:
    if limit < len(ELLIPSIS):
        raise ValueError("limit is shorter than the ellipsis")
    if len(text) <= limit:
        return text
    return text[: limit - len(ELLIPSIS)].rstrip() + ELLIPSIS


def title_case(text: str) -> str:
    words = text.split()
    cased = []
    for position, word in enumerate(words):
        small = word.lower() in SMALL_WORDS
        cased.append(word.lower() if small and 0 < position else word.capitalize())
    return " ".join(cased)


def word_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for word in text.lower().split():
        counts[word] = counts.get(word, 0) + 1
    return counts


def write_wrapped(path: Path, text: str, width: int = STANDARD_LINE_WIDTH) -> None:
    path.write_text("\n".join(wrap(text, width)) + "\n")
