"""Verifies plugins/dev-team/skills/cd-test-architecture/SKILL.md is wired
for stack-aware reference loading per
plans/stack-aware-reference-loading.md (Slice 2, issue #524).

Pattern source: plugins/dev-team/skills/test-design-advisor/SKILL.md:31, 62.

Ported from stack-aware-cd-test-architecture.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest
from _stack_aware_helpers import BANNED_TOKENS_RE, body_only

from _repo_root import REPO_ROOT

SKILLS_DIR = REPO_ROOT / "plugins" / "dev-team" / "skills"
PROFILES_DIR = REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "test-stack-profiles"
TARGET = SKILLS_DIR / "cd-test-architecture" / "SKILL.md"


def _section(text: str, start_pattern: str, end_pattern: str = r"^## ") -> str:
    lines = text.splitlines()
    collected = []
    on = False
    for line in lines:
        if re.match(start_pattern, line):
            on = True
            continue
        if on and re.match(end_pattern, line):
            on = False
        if on:
            collected.append(line)
    return "\n".join(collected)


@pytest.fixture(scope="module")
def text() -> str:
    return TARGET.read_text(encoding="utf-8")


def test_names_test_stack_profiles_and_cross_references_test_design_advisor(
    text: str,
) -> None:
    assert "test-stack-profiles" in text
    assert "test-design-advisor" in text
    assert PROFILES_DIR.is_dir()
    assert (SKILLS_DIR / "test-design-advisor" / "SKILL.md").is_file()


# contract-pin: path: manifest filenames Step 0 tells the agent to read in the target project to resolve a stack profile
def test_lists_all_six_manifest_tokens_for_stack_detection(text: str) -> None:
    step = _section(text, r"^### 0\. Detect stack", r"^### ")
    assert "package.json" in step
    assert re.search(r"\.csproj", step)
    assert re.search(r"pom\.xml|build\.gradle", step)
    assert "go.mod" in step
    assert re.search(r"pyproject\.toml|requirements\.txt", step)
    assert "htmx" in step


def test_documents_stack_flag_within_parse_arguments_section(text: str) -> None:
    hint = re.search(r"^argument-hint:(.*)$", text, re.MULTILINE)
    assert hint is not None
    assert "--stack" in hint.group(1)
    # Slice the file from '## Parse Arguments' to the next '## ' heading,
    # then assert --stack appears in that block.
    section = _section(text, r"^## Parse Arguments")
    assert "--stack" in section


def test_stack_ids_the_doc_names_resolve_to_profile_files(text: str) -> None:
    step = _section(text, r"^### 0\. Detect stack", r"^### ")
    refined = re.search(
        r"refined to ([\w-]+)/([\w-]+) via dependency, or to ([\w-]+) when", step
    )
    assert refined is not None, "Step 0 no longer names the refined stack ids"
    stack_ids = set(refined.groups())
    block = _section(text, r"^### Target architecture", r"^### ")
    assert "knowledge/test-stack-profiles/<stack>.md" in block
    missing = {sid for sid in stack_ids if not (PROFILES_DIR / f"{sid}.md").is_file()}
    assert not missing, sorted(missing)


def test_body_contains_no_language_specific_tokens(text: str) -> None:
    stripped = body_only(text)
    assert not BANNED_TOKENS_RE.search(stripped)
