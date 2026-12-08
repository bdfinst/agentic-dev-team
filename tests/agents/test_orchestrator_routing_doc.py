"""Tests for agents/orchestrator.md + CLAUDE.md model/effort documentation.

ADR 0026 (epic #1284) retired the band-to-model resolver hook, its helper,
and knowledge/model-routing.json in favor of the native model:/effort:
frontmatter contract the harness resolves itself. This file checks that the
plugin files the orchestrator, CLAUDE.md and the skills registry name still
exist, so a retired file cannot be referenced again.

Ported from tests/agents/orchestrator_routing_doc_tests.bats (issue #675:
bats -> pytest); rewritten for #1288.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

ORCH = REPO_ROOT / "plugins" / "dev-team" / "agents" / "orchestrator.md"
PLUGIN_DIR = REPO_ROOT / "plugins" / "dev-team"
CLAUDE_MD = PLUGIN_DIR / "CLAUDE.md"
PLUGIN_FILE_RE = re.compile(
    r"(?<![\w./-])((?:hooks|knowledge|agents|skills|scripts)/[a-z0-9_./-]*\.(?:py|json|md))"
)
PLUGIN_ROOT_REF_RE = re.compile(
    r"\$\{CLAUDE_PLUGIN_ROOT\}/((?:hooks|knowledge|agents|skills|scripts)/[a-z0-9_./-]*\.(?:py|json|md))"
)


@pytest.fixture(scope="module")
def orch_text() -> str:
    return ORCH.read_text(encoding="utf-8")


# contract-pin: anchor: ## Model/Effort Resolution heading that CLAUDE.md and skills-registry.md point at
def test_orchestrator_contains_model_effort_resolution_section(orch_text: str) -> None:
    assert re.search(r"^##.*Model/Effort Resolution", orch_text, re.MULTILINE)


@pytest.mark.parametrize("doc", [ORCH, CLAUDE_MD], ids=lambda path: path.name)
def test_plugin_files_a_doc_names_exist(doc: Path) -> None:
    text = doc.read_text(encoding="utf-8")
    # A ${CLAUDE_PLUGIN_ROOT}/ reference must resolve inside the plugin. A bare
    # one (the lookbehind skips prefixed ones) may also resolve from the repo
    # root, where CLAUDE.md's dev tools live.
    rooted = set(PLUGIN_ROOT_REF_RE.findall(text))
    bare = set(PLUGIN_FILE_RE.findall(text))
    assert rooted | bare, f"{doc.name} names no plugin files"
    missing = sorted(
        [name for name in rooted if not (PLUGIN_DIR / name).exists()]
        + [
            name
            for name in bare
            if not (PLUGIN_DIR / name).exists() and not (REPO_ROOT / name).exists()
        ]
    )
    assert missing == []


def test_skills_registry_command_table_files_all_exist() -> None:
    text = (PLUGIN_DIR / "knowledge" / "skills-registry.md").read_text(encoding="utf-8")
    files = re.findall(r"^\| `/[\w-]+` \| `([^`]+)`", text, re.MULTILINE)
    assert files
    assert [name for name in files if not (PLUGIN_DIR / name).exists()] == []
