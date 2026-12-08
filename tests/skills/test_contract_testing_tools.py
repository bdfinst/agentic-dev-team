"""Structure of contract-testing/references/tool-detection.md: the tool table,
the missing-tool rule, the timeout, and the single Microcks version pin. No
test starts a container or a network call."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    REPO_ROOT,
    fenced_blocks,
    h2_section,
    table_rows,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
TOOLS_FILE = SKILL_DIR / "references" / "tool-detection.md"
SPIKE_REPORT = REPO_ROOT / "docs" / "spikes" / "microcks-runtime-spike.md"

STACKS = ["Java", "Node", "Go", ".NET", "other"]
RUNTIME_STACK = "runtime"
INSTALL_COLUMNS = ["Install (macOS)", "Install (Linux)", "Install (Windows)"]
PIN_TAG = "microcks-pin"
PIN_KEYS = {"version", "uber", "uber-native", "async-minion"}
IMAGE_KEYS = PIN_KEYS - {"version"}
NATIVE_SUFFIX = "-native"
IMAGE_REGISTRY = "quay.io/microcks/"

# Commands that install software: a fenced block holding one would run it.
INSTALL_COMMAND = re.compile(
    r"\b(?:brew|apt|apt-get|dnf|yum|winget|choco|scoop)\s+install\b"
    r"|\bnpm\s+(?:install|i)\b"
    r"|\bgo\s+get\b"
    r"|\bdotnet\s+add\b"
    r"|\bpip3?\s+install\b"
)
ANY_FENCED_BLOCK = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
SPIKE_VERSION = re.compile(r"^Microcks version run: (\S+)$", re.MULTILINE)
MAX_TIMEOUT_SECONDS = 600
TIMEOUT_SECONDS = re.compile(r"(\d+) seconds")


@pytest.fixture(scope="module")
def tools_text() -> str:
    return TOOLS_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def skill_text() -> str:
    return SKILL_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def tool_rows(tools_text) -> dict[str, dict[str, str]]:
    return {row["Stack"]: row for row in table_rows(h2_section(tools_text, "Tools"))}


def install_commands_in_fences(text: str) -> list[str]:
    """Lines inside any fenced block (tagged or not) that install software."""
    return [
        line.strip()
        for block in ANY_FENCED_BLOCK.findall(text)
        for line in block.splitlines()
        if INSTALL_COMMAND.search(line)
    ]


def parse_pin(text: str) -> dict[str, str]:
    """The single pin block as a key-to-value map. Raises ValueError when the
    text holds no pin block or more than one, or when the keys or the version
    do not fit the pin."""
    blocks = fenced_blocks(text, PIN_TAG)
    if len(blocks) != 1:
        raise ValueError(f"expected one {PIN_TAG} block, found {len(blocks)}")
    pin = {}
    for line in blocks[0].splitlines():
        key, _, value = line.partition(":")
        pin[key.strip()] = value.strip()
    if set(pin) != PIN_KEYS:
        raise ValueError(f"pin keys {sorted(pin)} differ from {sorted(PIN_KEYS)}")
    version = pin["version"]
    for key in sorted(IMAGE_KEYS):
        tag = pin[key].rpartition(":")[2]
        expected = version + (NATIVE_SUFFIX if key == "uber-native" else "")
        if tag != expected:
            raise ValueError(f"{key} tag {tag!r} does not match version {version}")
    return pin


def test_table_holds_one_row_per_stack_and_the_runtime(tool_rows):
    assert list(tool_rows) == [*STACKS, RUNTIME_STACK]


@pytest.mark.parametrize("stack", [*STACKS, RUNTIME_STACK])
def test_each_stack_row_has_a_detect_and_an_install_command(tool_rows, stack):
    row = tool_rows[stack]
    assert row["Tool"]
    assert row["Detect command"]
    assert [col for col in INSTALL_COLUMNS if not row[col]] == []


# contract-pin: command: preflight detect commands named by the plan
def test_runtime_and_cli_rows_detect_with_the_documented_commands(tool_rows):
    assert tool_rows[RUNTIME_STACK]["Detect command"] == "`docker info`"
    assert tool_rows["other"]["Detect command"] == "`microcks version`"


def test_skill_has_no_fenced_block_that_installs_software(skill_text):
    assert install_commands_in_fences(skill_text) == []


def test_reference_has_no_fenced_block_that_installs_software(tools_text):
    assert install_commands_in_fences(tools_text) == []


@pytest.mark.parametrize(
    "fence_info", ["bash", "", "text", "microcks-pin"], ids=lambda t: t or "untagged"
)
def test_install_scan_flags_a_command_in_any_fenced_block(fence_info):
    text = f"prose\n```{fence_info}\nbrew install microcks/tap/microcks\n```\n"
    assert install_commands_in_fences(text) == ["brew install microcks/tap/microcks"]


def test_install_scan_ignores_a_command_in_a_table_cell():
    text = "| a |\n| --- |\n| `npm install x` |\n"
    assert install_commands_in_fences(text) == []


def test_pin_block_names_one_version_and_three_images_that_use_it(tools_text):
    pin = parse_pin(tools_text)
    assert re.fullmatch(r"\d+\.\d+\.\d+", pin["version"])
    assert [key for key in IMAGE_KEYS if not pin[key].startswith(IMAGE_REGISTRY)] == []


@pytest.mark.parametrize(
    ("block", "error"),
    [
        pytest.param("", "found 0", id="no pin block"),
        pytest.param(
            "version: 1.16.0\nuber: quay.io/microcks/microcks-uber:latest\n"
            "uber-native: quay.io/microcks/microcks-uber:1.16.0-native\n"
            "async-minion: quay.io/microcks/microcks-uber-async-minion:1.16.0",
            "does not match version",
            id="latest tag",
        ),
        pytest.param(
            "version: 1.16.0\nuber: quay.io/microcks/microcks-uber:1.16.0\n"
            "uber-native: quay.io/microcks/microcks-uber:1.16.0\n"
            "async-minion: quay.io/microcks/microcks-uber-async-minion:1.16.0",
            "uber-native tag",
            id="native tag without suffix",
        ),
        pytest.param(
            "version: 1.16.0\nuber: quay.io/microcks/microcks-uber:1.16.0",
            "keys",
            id="missing images",
        ),
    ],
)
def test_pin_parser_rejects_a_pin_that_does_not_fit(block, error):
    text = f"```{PIN_TAG}\n{block}\n```\n" if block else "no block\n"
    with pytest.raises(ValueError, match=error):
        parse_pin(text)


def test_pin_block_is_the_only_pin_block_in_the_skill_directory():
    holders = [
        path.name
        for path in sorted(SKILL_DIR.rglob("*.md"))
        if fenced_blocks(path.read_text(encoding="utf-8"), PIN_TAG)
    ]
    assert holders == [TOOLS_FILE.name]


def test_spike_report_ran_the_pinned_version(tools_text):
    versions = SPIKE_VERSION.findall(SPIKE_REPORT.read_text(encoding="utf-8"))
    assert versions == [parse_pin(tools_text)["version"]]


# contract-pin: anchor: the missing-tool section names its result and flag
def test_missing_tool_rule_covers_both_run_modes(tools_text):
    rule = h2_section(tools_text, "Missing tool")
    assert "--unattended" in rule
    assert rule.count("`not-run`") + rule.count("contract-testing-result: not-run") >= 2


def test_timeout_is_a_bounded_number_of_seconds(tools_text):
    found = TIMEOUT_SECONDS.findall(h2_section(tools_text, "Progress and timeout"))
    seconds = [int(n) for n in found]
    assert seconds
    assert all(0 < n <= MAX_TIMEOUT_SECONDS for n in seconds)
