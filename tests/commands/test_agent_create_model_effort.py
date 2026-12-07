"""Executable contract of /agent-create and /agent-add: the frontmatter
template emits the native model:/effort: keys (ADR 0026 supersedes ADR 0008),
the flags are documented, and the skill names the shipped agent contract.

Ported from tests/commands/agent_create_effort_tests.bats (issue #675:
bats -> pytest); rewritten for epic #1284's native-contract migration
(issue #1289).
"""

from __future__ import annotations

import re

import pytest
import yaml
from _plugin_dirs import frontmatter_block

from _repo_root import REPO_ROOT
from tests.commands._doc_refs import missing_refs

CREATE = (
    REPO_ROOT / "plugins" / "marketplace-dev" / "skills" / "agent-create" / "SKILL.md"
)
ADD = REPO_ROOT / "plugins" / "marketplace-dev" / "skills" / "agent-add" / "SKILL.md"


@pytest.fixture(scope="module")
def create_text() -> str:
    return CREATE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def add_text() -> str:
    return ADD.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# /agent-create authors the native model:/effort: contract
# ---------------------------------------------------------------------------


# contract-pin: frontmatter: agent-create template emits the model and effort keys
def test_agent_create_frontmatter_template_declares_model_and_effort(
    create_text: str,
) -> None:
    assert re.search(r"^model: <alias\|full-id\|inherit>", create_text, re.MULTILINE)
    assert re.search(r"^effort: <level>", create_text, re.MULTILINE)


# contract-pin: command: /agent-create --model and --effort flags
def test_agent_create_documents_model_and_effort_flags(create_text: str) -> None:
    assert re.search(r"--model", create_text)
    assert re.search(r"--effort", create_text)


def test_agent_create_lists_native_model_and_effort_enums(create_text: str) -> None:
    for value in ("sonnet", "opus", "haiku", "fable", "inherit"):
        assert value in create_text
    for value in ("low", "medium", "high", "xhigh", "max"):
        assert value in create_text


def test_agent_create_documents_optional_native_fields(create_text: str) -> None:
    for flag in (
        "--memory",
        "--isolation",
        "--color",
        "--max-turns",
        "--background",
        "--skills",
    ):
        assert flag in create_text, f"{flag} not documented"


def test_agent_create_names_the_shipped_agent_contract() -> None:
    assert not missing_refs(CREATE, {"agent-contract.json"}, "knowledge")


# contract-pin: frontmatter: model and effort live in the frontmatter template only, never as body lines
def test_agent_create_body_template_omits_effort_line(create_text: str) -> None:
    # Single source of truth: model/effort live in the frontmatter template
    # only. The body skeleton must not restate either as a body-level line.
    assert not re.search(r"Effort: <low\|medium\|high>", create_text)
    assert "Model tier:" not in create_text


# ---------------------------------------------------------------------------
# /agent-add authors the native contract and drops the retired --tier flag
# ---------------------------------------------------------------------------


def test_agent_add_documents_model_and_effort_flags() -> None:
    frontmatter = yaml.safe_load(frontmatter_block(ADD))
    flags = set(re.findall(r"--[a-z-]+", frontmatter["argument-hint"]))
    assert flags >= {"--model", "--effort"}
    assert flags.isdisjoint({"--tier"})


def test_agent_add_documents_optional_native_fields(add_text: str) -> None:
    for flag in (
        "--memory",
        "--isolation",
        "--color",
        "--max-turns",
        "--background",
        "--skills",
    ):
        assert flag in add_text, f"{flag} not documented"
