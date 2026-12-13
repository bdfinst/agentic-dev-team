"""tests/scripts/test_tier_signals_path_patterns.py — gitignore-style path matching."""

from __future__ import annotations

import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

from tier_signals import path_patterns

# A pattern that backtracks exponentially would run for minutes; the child
# process gets this hard limit, so a regression fails instead of hanging.
MATCH_TIMEOUT_SECONDS = 20


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("*.py", "a.py", True),
        ("*.py", "src/deep/a.py", True),
        ("*.py", "a.js", False),
        ("a.py", "src/a.py", True),
        ("/a.py", "a.py", True),
        ("/a.py", "src/a.py", False),
        ("src/", "src/a.py", True),
        ("src/", "src/deep/a.py", True),
        ("src/", "lib/src/a.py", True),
        ("/src/", "lib/src/a.py", False),
        ("src/", "src", False),
        ("src", "src/a.py", True),
        ("src/*.py", "src/a.py", True),
        ("src/*.py", "src/sub/a.py", False),
        ("src/*.py", "lib/src/a.py", False),
        ("docs/**", "docs/a/b.md", True),
        ("docs/**", "docs", False),
        ("**/auth/**", "src/auth/login.py", True),
        ("**/auth/**", "auth/login.py", True),
        ("**/auth/**", "src/authz/login.py", False),
        ("src/**/a.py", "src/a.py", True),
        ("src/**/a.py", "src/x/y/a.py", True),
        ("?.py", "a.py", True),
        ("?.py", "ab.py", False),
        ("*", "src/a.py", True),
        ("a.b", "axb", False),
        ("", "a.py", False),
        ("/", "a.py", False),
    ],
)
def test_match_path_patterns_follows_gitignore_style_globs(
    pattern: str, path: str, expected: bool
) -> None:
    assert path_patterns.match_path_patterns([pattern], path) is expected


@pytest.mark.parametrize(
    "pattern",
    ["*a" * 20 + "*b", "*a" * 6 + "*b", "**/" * 12 + "*a*a*a*b", "?*" * 20 + "b"],
    ids=["twenty-stars", "six-stars", "many-double-stars", "question-stars"],
)
def test_match_path_patterns_finishes_on_patterns_with_many_wildcards(
    pattern: str,
) -> None:
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from tier_signals import path_patterns;"
        "print(path_patterns.match_path_patterns([sys.argv[2]], 'a' * 200))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(LIB), pattern],
        capture_output=True,
        text=True,
        timeout=MATCH_TIMEOUT_SECONDS,
        check=True,
    )
    assert done.stdout.strip() == "False"


def test_match_path_patterns_still_matches_wildcard_heavy_patterns() -> None:
    assert path_patterns.match_path_patterns(["*a*a*a*b"], "xaxaxaxb")
    assert path_patterns.match_path_patterns(["***.py"], "src/a.py")
    assert not path_patterns.match_path_patterns(["*a*a*a*b"], "xaxaxax")


def test_match_path_patterns_is_true_when_any_pattern_matches() -> None:
    assert path_patterns.match_path_patterns(["lib/", "src/"], "src/a.py")
    assert not path_patterns.match_path_patterns(["lib/", "docs/"], "src/a.py")
    assert not path_patterns.match_path_patterns([], "src/a.py")


def test_match_path_patterns_ignores_a_leading_dot_slash_on_the_path() -> None:
    assert path_patterns.match_path_patterns(["/src/"], "./src/a.py")
