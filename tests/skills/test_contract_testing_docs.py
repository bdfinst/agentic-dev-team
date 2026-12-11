"""The docs that list `/contract-testing` link the REST profile and the checklist.

A doc counts as listing them when a markdown link in its text resolves to the
file. A link in a fenced block, a link to another file, and a web link do not
count. `docs/skills.md` is not in the list: the generator builds its row from the
`description` of SKILL.md and writes no other link, so the row cannot carry them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from skill_doc_helpers import PLUGIN_ROOT

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
REST_PROFILE = SKILL_DIR / "references" / "profiles" / "rest.md"
CHECKLIST = PLUGIN_ROOT / "knowledge" / "contract-test-checklist.md"
LISTING_DOCS = [
    PLUGIN_ROOT / "knowledge" / "skills-registry.md",
    PLUGIN_ROOT / "knowledge" / "cd-test-architecture.md",
    PLUGIN_ROOT / "knowledge" / "microservice-testing.md",
    PLUGIN_ROOT / "docs" / "developer-notes.md",
]

FENCED_BLOCK = re.compile(r"^(`{3,}|~{3,}).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def linked_files(text: str, doc: Path) -> set[Path]:
    """The local files that markdown links in `text` point to, resolved from `doc`.
    Links inside a fenced block and web links are left out."""
    prose = FENCED_BLOCK.sub("", text)
    targets = (link.partition("#")[0] for link in LINK.findall(prose))
    return {
        (doc.parent / target).resolve()
        for target in targets
        if target and "://" not in target
    }


@pytest.mark.parametrize("doc", LISTING_DOCS, ids=lambda doc: doc.name)
@pytest.mark.parametrize("target", [REST_PROFILE, CHECKLIST], ids=lambda t: t.name)
def test_each_listing_doc_links_the_rest_profile_and_the_checklist(doc, target):
    assert target.resolve() in linked_files(doc.read_text(encoding="utf-8"), doc)


@pytest.mark.parametrize(
    ("text", "linked"),
    [
        pytest.param("See rest.md for the profile.", False, id="no-link"),
        pytest.param(
            "[profile](../skills/contract-testing/references/profiles/microcks-only.md)",
            False,
            id="another-profile",
        ),
        pytest.param(
            "```\n[profile](../skills/contract-testing/references/profiles/rest.md)\n```",
            False,
            id="link-in-a-fenced-block",
        ),
        pytest.param(
            "[profile](https://example.test/references/profiles/rest.md)",
            False,
            id="web-link",
        ),
        pytest.param(
            "[profile](../skills/contract-testing/references/profiles/rest.md#test-types)",
            True,
            id="link-with-an-anchor",
        ),
    ],
)
def test_the_link_check_counts_only_a_prose_link_to_the_file(text, linked):
    doc = PLUGIN_ROOT / "knowledge" / "x.md"
    assert (REST_PROFILE.resolve() in linked_files(text, doc)) is linked
