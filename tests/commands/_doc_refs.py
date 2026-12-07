"""Check that files a skill or command doc names are shipped in the repo."""

from __future__ import annotations

from _repo_root import REPO_ROOT


def _search_dirs(subdir: str) -> list:
    return [REPO_ROOT / subdir, *sorted((REPO_ROOT / "plugins").glob(f"*/{subdir}"))]


def missing_refs(doc_text: str, expected: set[str], subdir: str) -> set[str]:
    """Return the names in `expected` that `doc_text` does not name or that no
    `<subdir>/` directory in the repo ships (`scripts`, `knowledge`, `skills`)."""
    return {
        name
        for name in expected
        if name not in doc_text
        or not any((d / name).exists() for d in _search_dirs(subdir))
    }
