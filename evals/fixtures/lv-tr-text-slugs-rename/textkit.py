"""Small text helpers: URL slugs, word truncation and initials."""

import re

SLUG_LENGTH_LIMIT = 40


def slugify(title):
    if not isinstance(title, str):
        raise TypeError("title must be a string")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:SLUG_LENGTH_LIMIT].rstrip("-")


def truncate_words(text, limit):
    if limit < 1:
        raise ValueError("limit must be at least 1")
    words = text.split()
    if len(words) <= limit:
        return " ".join(words)
    return " ".join(words[:limit]) + "..."


def initials(name):
    parts = name.split()
    if not parts:
        raise ValueError("name has no words")
    return "".join(part[0].upper() for part in parts)
