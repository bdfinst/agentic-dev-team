"""hooks/lib/dependency_file_classifier.py — the PR gate's dependency-only
exemption predicate.

A branch whose diff changes only dependency manifests, lockfiles and
documentation needs no code review: `gh pr create` passes without a
`.pr-review-passed` marker. The decision rests on the changed paths alone — it
never reads the ledger and never inspects a manifest's contents.

The set is closed. Matching is by lower-cased basename at any directory depth,
so a fixture manifest counts, plus the `requirements*.txt` family and the
`requirements/*.txt` pip layout. Documentation files may accompany them, but at
least one dependency file must be present: a documentation-only branch keeps
its own exemption (`pre_commit_doc_classifier.is_doc_only_changeset`), which
this predicate must not loosen. `is_doc_only_changeset` deliberately denylists
`requirements*.txt`, so the two predicates stay separate.

Stdlib only.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from doc_classification import (
    CORE_FUNCTIONAL_CONFIG_SEGMENTS,
    FUNCTIONAL_CONFIG_NAMES,
)
from pre_commit_doc_classifier import is_doc_only_changeset

DEPENDENCY_FILE_NAMES = frozenset(
    {
        # npm, yarn, pnpm
        "package.json",
        "package-lock.json",
        "npm-shrinkwrap.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        # pip, pipenv, poetry, uv
        "pipfile",
        "pipfile.lock",
        "poetry.lock",
        "uv.lock",
        # maven, gradle
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "gradle.lockfile",
        # go, cargo
        "go.mod",
        "go.sum",
        "cargo.toml",
        "cargo.lock",
        # bundler, composer
        "gemfile",
        "gemfile.lock",
        "composer.json",
        "composer.lock",
    }
)

_REQUIREMENTS_NAME = re.compile(r"^requirements[^/]*\.txt$")


def _is_dependency_file(path: str) -> bool:
    parts = [p for p in path.replace("\\", "/").lower().split("/") if p]
    if not parts:
        return False
    name = parts[-1]
    # Functional Claude config (prompts, knowledge, agents, ...) is never a
    # dependency file, whatever its name or parent directory.
    if name in FUNCTIONAL_CONFIG_NAMES or any(
        seg in CORE_FUNCTIONAL_CONFIG_SEGMENTS for seg in parts
    ):
        return False
    if name in DEPENDENCY_FILE_NAMES or _REQUIREMENTS_NAME.match(name):
        return True
    return name.endswith(".txt") and "requirements" in parts[:-1]


def is_dependency_only_changeset(files: list[str]) -> bool:
    """True when every path is a dependency file or documentation and at least
    one is a dependency file. An empty or all-blank list is never exempt."""
    saw_dependency = False
    for raw in files:
        name = raw.strip()
        if not name:
            continue
        if _is_dependency_file(name):
            saw_dependency = True
        elif not is_doc_only_changeset([name]):
            return False
    return saw_dependency
