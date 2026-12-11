"""`is_dependency_only_changeset`: the PR gate's dependency-only exemption."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_HOOKS_LIB = Path(__file__).resolve().parents[2] / "hooks" / "lib"
if str(_HOOKS_LIB) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB))

from dependency_file_classifier import (  # type: ignore[import-not-found]
    is_dependency_only_changeset,
)


@pytest.mark.parametrize(
    "files",
    [
        ["package.json"],
        ["package-lock.json", "package.json"],
        ["evals/fixtures/app/package.json"],
        ["requirements.txt"],
        ["requirements-dev.txt", "svc/requirements/base.txt"],
        ["pom.xml", "module/pom.xml"],
        ["yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json"],
        ["Pipfile", "Pipfile.lock", "poetry.lock", "uv.lock"],
        ["build.gradle", "build.gradle.kts", "gradle.lockfile"],
        ["go.mod", "go.sum", "Cargo.toml", "Cargo.lock"],
        ["Gemfile", "Gemfile.lock", "composer.json", "composer.lock"],
        ["PACKAGE-LOCK.JSON"],
        ["package.json", "docs/guide.md"],
        ["requirements-test.txt"],
        ["requirements_prod.txt"],
        ["svc/requirements/base.txt"],
        ["  package.json  "],
        ["package.json", ""],
        ["svc\\package.json"],
    ],
)
def test_dependency_files_are_exempt(files: list[str]) -> None:
    assert is_dependency_only_changeset(files) is True


@pytest.mark.parametrize(
    "files",
    [
        [],
        [""],
        ["app.py"],
        ["package.json", "app.py"],
        ["package.json.bak"],
        ["packages/core/index.js"],
        ["docs/guide.md"],
        ["requirements.py"],
        ["requirements/base.py"],
        ["scripts/package.json.js"],
        ["prompts/requirements/system.txt", "package.json"],
        [".claude/requirements/x.txt", "package.json"],
        ["knowledge/requirements/rules.txt"],
        ["requirements-notes.md"],
        ["svc\\app.py", "package.json"],
    ],
)
def test_anything_else_keeps_the_full_gate(files: list[str]) -> None:
    assert is_dependency_only_changeset(files) is False
