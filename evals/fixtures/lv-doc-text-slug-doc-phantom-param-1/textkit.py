"""Small text helpers: slugs, truncation, word wrapping and digit masking."""

from __future__ import annotations

import re
import unicodedata

_NON_SLUG = re.compile(r"[^a-z0-9]+")
_WORD = re.compile(r"\S+")


def slugify(text: str, max_length: int = 60) -> str:
    """Turn a title into a lowercase, hyphen-separated URL slug.

    Args:
        text (str): The title to convert.
        max_length (int): Longest slug to return. Defaults to 60.

    Returns:
        str: The slug, without leading or trailing hyphens.

    Raises:
        ValueError: If max_length is less than 1.
    """
    if max_length < 1:
        raise ValueError("max_length must be at least 1")
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = _NON_SLUG.sub("-", ascii_text.lower()).strip("-")
    # drop a trailing hyphen left by the cut
    return slug[:max_length].rstrip("-")


def truncate(text: str, width: int, marker: str = "...") -> str:
    """Shorten text to at most width characters, ending with a marker.

    Args:
        text (str): The text to shorten.
        width (int): Maximum length of the result, marker included.
        marker (str): Suffix that shows text was cut. Defaults to "...".

    Returns:
        str: The original text if it fits, otherwise the cut text plus the marker.

    Raises:
        ValueError: If width is smaller than the marker.
    """
    if width < len(marker):
        raise ValueError("width is smaller than the marker")
    if len(text) <= width:
        return text
    return text[: width - len(marker)] + marker


def word_count(text: str) -> int:
    """Count whitespace-separated words.

    Args:
        text (str): The text to count.

    Returns:
        int: The number of words, zero for blank text.
    """
    return len(_WORD.findall(text))


def wrap_words(text: str, width: int) -> list[str]:
    """Split text into lines no longer than width, breaking between words.

    Args:
        text (str): The text to wrap.
        width (int): Maximum line length in characters.
        indent (int): Spaces to put before each line. Defaults to 0.

    Returns:
        list[str]: The lines in order. A single word longer than width gets its own line.
    """
    lines: list[str] = []
    current = ""
    for word in _WORD.findall(text):
        candidate = f"{current} {word}".strip()
        if len(candidate) <= width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def mask_digits(text: str, keep_last: int = 4, mask: str = "*") -> str:
    """Replace all but the last digits of a number string with a mask character.

    Args:
        text (str): A string that may hold digits, such as a card number.
        keep_last (int): How many trailing digits stay visible. Defaults to 4.
        mask (str): The replacement character. Defaults to "*".

    Returns:
        str: The text with earlier digits masked and other characters unchanged.
    """
    # only digits count toward keep_last
    digit_positions = [i for i, char in enumerate(text) if char.isdigit()]
    hidden = set(digit_positions[: max(len(digit_positions) - keep_last, 0)])
    return "".join(mask if i in hidden else char for i, char in enumerate(text))


def initials(name: str) -> str:
    """Return the uppercase first letters of each word in a name.

    Args:
        name (str): A full name such as "ada lovelace".

    Returns:
        str: The initials joined together, for example "AL".
    """
    return "".join(word[0].upper() for word in _WORD.findall(name))
