"""Tests for agents/session-analysis.md schema compliance additions.

Ported from tests/agents/session_analysis_schema_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

AGENT = REPO_ROOT / "plugins" / "dev-team" / "agents" / "session-analysis.md"


@pytest.fixture(scope="module")
def text() -> str:
    return AGENT.read_text(encoding="utf-8")


# contract-pin: schema-field: status pass|warn|fail|skip output field, required by hooks/eval_compliance_check.py
def test_has_json_output_schema_with_status_field(text: str) -> None:
    assert '"status": "pass|warn|fail|skip"' in text


# contract-pin: schema-field: error/warning/suggestion severity values, required by hooks/eval_compliance_check.py
def test_has_severity_definitions_covering_error_warning_suggestion(
    text: str,
) -> None:
    assert re.search(
        r"severity.*error.*warning|error.*warning.*suggestion", text, re.IGNORECASE
    )
    assert re.search(r"error.*warning.*suggestion", text, re.IGNORECASE)


# contract-pin: anchor: ## Skip heading, required by hooks/eval_compliance_check.py
def test_has_skip_section(text: str) -> None:
    assert "## Skip" in text


# contract-pin: schema-field: Context needs, read by hooks/eval_compliance_check.py
def test_has_context_needs_full_file_line(text: str) -> None:
    assert "Context needs: full-file" in text
