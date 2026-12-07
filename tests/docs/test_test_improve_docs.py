"""Docs + diagram + registry checks for /test-improve. Issue #536, Slice 12.

Ported from tests/docs/test_improve_docs_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

PLUGIN_DIR = REPO_ROOT / "plugins" / "dev-team"
DOCS_DIR = PLUGIN_DIR / "docs"
KNOWLEDGE_DIR = PLUGIN_DIR / "knowledge"
SVG = DOCS_DIR / "diagrams" / "test-improve-flow.svg"


def test_test_improve_flow_svg_exists_and_is_valid_svg() -> None:
    assert SVG.is_file()
    text = SVG.read_text(encoding="utf-8")
    assert re.search(r"<svg ", text)
    assert re.search(r"</svg>", text)


def test_test_improve_flow_svg_carries_text_labels_for_all_10_phases() -> None:
    text = SVG.read_text(encoding="utf-8")
    for phase in (
        "Phase 0",
        "Phase 1",
        "Phase 2",
        "Phase 3",
        "Phase 4",
        "Phase 5",
        "Phase 6",
        "Phase 7",
        "Phase 8",
        "Phase 9",
    ):
        assert phase in text, f"missing: {phase}"


# contract-pin: anchor: workflows.md `## /test-improve` heading that its table of contents links to as #test-improve
def test_workflows_doc_has_test_improve_section_header() -> None:
    text = (DOCS_DIR / "workflows.md").read_text(encoding="utf-8")
    assert re.search(r"^## `?/test-improve", text, re.MULTILINE)


# contract-pin: path: diagrams/test-improve-flow.svg embed in agent-architecture.md
def test_agent_architecture_doc_embeds_test_improve_flow_svg() -> None:
    text = (DOCS_DIR / "agent-architecture.md").read_text(encoding="utf-8")
    assert re.search(r"diagrams/test-improve-flow\.svg", text)


def test_skills_doc_has_test_improve_row() -> None:
    text = (DOCS_DIR / "skills.md").read_text(encoding="utf-8")
    row = re.search(
        r"^\| `/test-improve` \|.*\(https://github\.com/[^)]*?/blob/main/([^)]+)\)",
        text,
        re.MULTILINE,
    )
    assert row is not None
    assert (REPO_ROOT / row.group(1)).is_file()


def test_skills_registry_has_test_improve_row() -> None:
    text = (KNOWLEDGE_DIR / "skills-registry.md").read_text(encoding="utf-8")
    row = re.search(r"^\| `/test-improve` \| `([^`]+)`", text, re.MULTILINE)
    assert row is not None
    assert (PLUGIN_DIR / row.group(1)).is_file()


def test_agent_registry_has_test_improve_row() -> None:
    text = (KNOWLEDGE_DIR / "agent-registry.md").read_text(encoding="utf-8")
    row = re.search(r"^\| Test Improve \| `([^`]+)`", text, re.MULTILINE)
    assert row is not None
    assert (PLUGIN_DIR / row.group(1)).is_file()
