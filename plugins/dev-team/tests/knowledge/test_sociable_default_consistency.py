"""Checks that the four pre-existing normative locations agree with
knowledge/internal-collaborator-doubling.md: each cites it by a path that
resolves, the old co-equal solitary/sociable wording is gone, and the core
principle in component-test-patterns.md distinguishes internal collaborators.

The non-duplication check bounds *known-phrase* duplication (the two exact
co-equal sentences that were replaced) — it cannot prove no paraphrase of the
rule exists anywhere in the tree; that is a human /code-review judgment, not a
grep.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

KNOWLEDGE = REPO_ROOT / "plugins" / "dev-team" / "knowledge"
PYRAMID = KNOWLEDGE / "test-pyramid.md"
DOUBLES = KNOWLEDGE / "test-doubles.md"
CD_ARCH = KNOWLEDGE / "cd-test-architecture.md"
COMPONENT_PATTERNS = KNOWLEDGE / "component-test-patterns.md"

OLD_PYRAMID_PHRASE = (
    "Both are legitimate; sociable unit tests catch wiring bugs solitary ones miss"
)
OLD_CD_ARCH_PHRASE = "Both are deterministic and pre-merge."


@pytest.fixture(scope="module")
def pyramid_text() -> str:
    return PYRAMID.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def doubles_text() -> str:
    return DOUBLES.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def cd_arch_text() -> str:
    return CD_ARCH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def component_patterns_text() -> str:
    return COMPONENT_PATTERNS.read_text(encoding="utf-8")


_RULE_FILE = "internal-collaborator-doubling.md"


def _assert_cites_the_rule_file(text: str, citing: Path) -> None:
    cited = re.findall(rf"`([\w./-]*{re.escape(_RULE_FILE)})`", text)
    assert cited, f"{citing.name} cites no {_RULE_FILE}"
    for ref in cited:
        assert (citing.parent / ref).is_file(), ref


# --- test-pyramid.md ---


def test_pyramid_old_coequal_phrase_removed(pyramid_text: str) -> None:
    assert OLD_PYRAMID_PHRASE not in pyramid_text


def test_pyramid_cites_normative_source(pyramid_text: str) -> None:
    _assert_cites_the_rule_file(pyramid_text, PYRAMID)


def test_pyramid_asserts_every_double_names_a_blocker(pyramid_text: str) -> None:
    # AC1 (plan-review-acceptance blocker fix): the paragraph must actually
    # state the qualifier, not just mention "sociable"/"default" nearby.
    sentence = re.search(r'"Unit" can be.*?\.\s*See', pyramid_text, re.DOTALL)
    assert sentence, "solitary/sociable definition paragraph not found"
    fragment = sentence.group(0)
    assert re.search(r"\bevery\b", fragment, re.IGNORECASE)
    assert re.search(r"\bblocker", fragment, re.IGNORECASE)


# --- test-doubles.md ---


def test_doubles_misuse_row_cites_normative_source(doubles_text: str) -> None:
    _assert_cites_the_rule_file(doubles_text, DOUBLES)


# --- cd-test-architecture.md ---


def test_cd_arch_cites_normative_source(cd_arch_text: str) -> None:
    _assert_cites_the_rule_file(cd_arch_text, CD_ARCH)


# --- component-test-patterns.md ---


def test_component_patterns_core_principle_distinguishes_internal(
    component_patterns_text: str,
) -> None:
    # Design-review fix: a bare citation isn't enough — the principle text
    # itself must distinguish "internal collaborator" from "systems the
    # team doesn't control", not just point elsewhere. Anchored to the
    # "Core principle" paragraph specifically (test-review finding): a
    # whole-document substring check would pass even if "internal" only
    # appeared in an unrelated sentence.
    match = re.search(
        r"Core principle.*?internal.*?internal-collaborator-doubling\.md",
        component_patterns_text,
        re.DOTALL,
    )
    assert match, (
        "Core principle paragraph doesn't distinguish internal collaborators or cite the rule file"
    )


# --- Tree-wide non-duplication (AC3: "anywhere in the tree") ---


def _iter_plugin_md_files():
    plugin_root = REPO_ROOT / "plugins" / "dev-team"
    yield from plugin_root.rglob("*.md")


@pytest.mark.parametrize("old_phrase", [OLD_PYRAMID_PHRASE, OLD_CD_ARCH_PHRASE])
def test_old_coequal_phrases_not_duplicated_anywhere(old_phrase: str) -> None:
    # Both old phrases were rewritten in place (comma/qualifier replacing
    # the bare period), so neither should match verbatim anywhere,
    # including in the two files that originally carried them.
    offenders = [
        str(path.relative_to(REPO_ROOT))
        for path in _iter_plugin_md_files()
        if old_phrase in path.read_text(encoding="utf-8", errors="ignore")
    ]
    assert not offenders, f"Old co-equal phrase leaked into: {offenders}"
