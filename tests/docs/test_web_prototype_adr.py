"""The web-prototype ADR records the entry-point decision and its v1 limits (#2557)."""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

ADR_DIR = REPO_ROOT / "docs" / "adr"


def _adr_path():
    matches = sorted(ADR_DIR.glob("[0-9][0-9][0-9][0-9]-web-prototype-skill.md"))
    assert len(matches) == 1, f"expected one web-prototype ADR, found {matches}"
    return matches[0]


def _section(heading: str) -> str:
    text = _adr_path().read_text(encoding="utf-8")
    match = re.search(
        rf"^## {heading}\n\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE
    )
    assert match, f"no {heading} section"
    return match.group(1)


def test_status_is_accepted():
    assert _section("Status").lstrip().startswith("Accepted")


@pytest.mark.parametrize(
    ("rule", "pattern"),
    [
        (
            "proto branches skip the Task Size Gate",
            r"On a `proto/\*` branch[^.]*\bnever runs the Task Size Gate",
        ),
        ("prototype code is never merged", r"Prototype code is never merged"),
        ("prototypes run in a separate worktree", r"\bown git worktree\b"),
        (
            "the push guard covers any push that could create or update a proto ref",
            (
                r"push guard hook blocks any `git push` that could create or "
                r"update a `proto/\*` ref"
            ),
        ),
    ],
)
def test_decision_states_each_design_rule(rule, pattern):
    assert re.search(pattern, _section("Decision")), rule


@pytest.mark.parametrize(
    ("limit", "pattern"),
    [
        ("v1 is POSIX only", r"v1 is POSIX only"),
        ("the push guard is best effort", r"push guard is best effort"),
        (
            "the scope thresholds are uncalibrated",
            r"thresholds\b[^.]*\bare uncalibrated",
        ),
    ],
)
def test_decision_states_each_v1_limit(limit, pattern):
    assert re.search(pattern, _section("Decision")), limit


def test_relative_links_in_the_adr_resolve():
    text = _adr_path().read_text(encoding="utf-8")
    targets = re.findall(r"\]\((?!https?://|#)([^)#\s]+)", text)
    assert targets, "the ADR has no relative links to check"
    for target in targets:
        assert (ADR_DIR / target).resolve().exists(), target


def test_index_lists_the_adr_with_its_title_and_file():
    path = _adr_path()
    title_match = re.match(r"# (\d+)\. (.+)", path.read_text(encoding="utf-8"))
    assert title_match, "ADR has no numbered title"
    number, adr_title = title_match.groups()
    assert path.name.startswith(f"{int(number):04d}-")
    index_text = (ADR_DIR / "README.md").read_text(encoding="utf-8")
    assert index_text.count(f"* [{number}. {adr_title}]({path.name})") == 1
