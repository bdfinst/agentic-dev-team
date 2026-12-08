"""Structure of contract-testing/references/contract-artifacts.md: the API-type
table, the other-tool table, the draft rules, and the ban on setting Microcks
AI Copilot in any fenced block of the skill. No test starts a container."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import PLUGIN_ROOT, h2_section, table_rows

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
ARTIFACTS_FILE = SKILL_DIR / "references" / "contract-artifacts.md"

EXPECTED_RUNNERS = {
    "OPEN_API_SCHEMA",
    "ASYNC_API_SCHEMA",
    "GRPC_PROTOBUF",
    "GRAPHQL_SCHEMA",
    "SOAP_HTTP",
    "SOAP_UI",
}
API_TYPE_COUNT = 5
EXPECTED_TOOLS = ["Pact", "Spring Cloud Contract", "Specmatic"]

# Any spelling of the Microcks AI Copilot setting: the property key
# `ai-copilot.*`, or its environment-variable form `AI_COPILOT_*`.
COPILOT_SETTING = re.compile(r"ai[-_]copilot", re.IGNORECASE)
ANY_FENCED_BLOCK = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
RUNNER_TOKEN = re.compile(r"`([A-Z_]+)`")


@pytest.fixture(scope="module")
def artifacts_text() -> str:
    return ARTIFACTS_FILE.read_text(encoding="utf-8")


def copilot_settings_in_fences(text: str) -> list[str]:
    """Lines inside any fenced block (tagged or not) that name the Copilot setting."""
    return [
        line.strip()
        for block in ANY_FENCED_BLOCK.findall(text)
        for line in block.splitlines()
        if COPILOT_SETTING.search(line)
    ]


def runners_of(rows: list[dict[str, str]]) -> set[str]:
    return {token for row in rows for token in RUNNER_TOKEN.findall(row["Runner"])}


def test_api_type_table_has_five_rows(artifacts_text):
    rows = table_rows(h2_section(artifacts_text, "API types"))
    assert len(rows) == API_TYPE_COUNT
    assert [row["API"] for row in rows if not row["Contract artifact"]] == []


def test_api_type_table_names_each_runner(artifacts_text):
    rows = table_rows(h2_section(artifacts_text, "API types"))
    assert runners_of(rows) == EXPECTED_RUNNERS


def test_runner_check_fails_when_a_runner_row_is_missing(artifacts_text):
    rows = table_rows(h2_section(artifacts_text, "API types"))
    without_grpc = [row for row in rows if row["API"] != "gRPC"]
    assert runners_of(without_grpc) != EXPECTED_RUNNERS


def test_other_tool_table_lists_each_tool_with_a_detect_signal(artifacts_text):
    rows = table_rows(h2_section(artifacts_text, "Other contract tools"))
    assert [row["Tool"] for row in rows] == EXPECTED_TOOLS
    assert [row["Tool"] for row in rows if not row["Detect signal"]] == []


# contract-pin: anchor: the rules name their result values
def test_other_tool_rule_blocks_under_both_flags(artifacts_text):
    rule = h2_section(artifacts_text, "Other contract tools")
    assert "`--unattended` or `--approved`" in rule
    assert "`blocked`" in rule


# contract-pin: anchor: the draft rules name their result and the next command
def test_draft_rules_cover_the_unattended_and_approved_form(artifacts_text):
    rules = h2_section(artifacts_text, "Drafts")
    assert "`--unattended` or `--approved`" in rules
    assert "`draft-only`" in rules
    assert "`/contract-testing <component>`" in rules


def test_skill_directory_sets_no_copilot_option_in_a_fenced_block():
    offenders = {
        path.name: copilot_settings_in_fences(path.read_text(encoding="utf-8"))
        for path in sorted(SKILL_DIR.rglob("*.md"))
    }
    assert {name: lines for name, lines in offenders.items() if lines} == {}


@pytest.mark.parametrize(
    "fence_info", ["bash", "", "yaml", "properties"], ids=lambda t: t or "untagged"
)
@pytest.mark.parametrize(
    "line",
    ["ai-copilot.enabled=true", "AI_COPILOT_ENABLED=true", "-Dai-copilot.enabled=true"],
)
def test_copilot_scan_flags_a_setting_in_any_fenced_block(fence_info, line):
    text = f"prose\n```{fence_info}\n{line}\n```\n"
    assert copilot_settings_in_fences(text) == [line]


def test_copilot_scan_ignores_prose_that_states_the_ban():
    text = (
        "The skill never sets `ai-copilot.enabled`.\n\n```bash\nmicrocks version\n```\n"
    )
    assert copilot_settings_in_fences(text) == []


# contract-pin: anchor: the ban names the real Microcks property
def test_copilot_section_names_the_banned_property(artifacts_text):
    assert "`ai-copilot.enabled`" in h2_section(artifacts_text, "AI Copilot")
