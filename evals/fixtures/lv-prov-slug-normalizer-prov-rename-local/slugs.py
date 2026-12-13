"""Turn titles into URL slugs.

Written during an autonomous /build run (commit "build: slug rules").
"""

import re
import unicodedata

SEPARATOR = "-"
DEFAULT_SLUG = "untitled"


def normalize(title: str) -> str:
    # ADR-0012: NFKC folds full-width and compatibility characters, so one title
    # always yields one slug. NFC would leave full-width letters untouched.
    return unicodedata.normalize("NFKC", title)


def strip_accents(text: str) -> str:
    # ADR-0012: decompose with NFD, then drop combining marks, so "é" becomes "e".
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def slugify(title: str, max_length: int = 80) -> str:
    text = strip_accents(normalize(title)).lower()
    # Rule SL2: any run of characters outside a-z and 0-9 is one separator.
    text = re.sub(r"[^a-z0-9]+", SEPARATOR, text).strip(SEPARATOR)
    if not text:
        return DEFAULT_SLUG
    # Rule SL3: cut at 80 characters, then drop a dangling separator.
    return text[:max_length].rstrip(SEPARATOR)


def encode_for_url(slug: str) -> bytes:
    # Rule SL4: slugs go on the wire as UTF-8 and never as Latin-1.
    return slug.encode("utf-8")


def is_reserved(slug: str) -> bool:
    # Rule SL5: these three words are routes of the site, so they are never slugs.
    return slug in {"admin", "login", "api"}
