"""Structure of contract-testing/references/tool-detection.md: the tool table,
the timeout, and the single Microcks version pin. No test starts a container
or a network call."""

from __future__ import annotations

import re
import sys

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    REPO_ROOT,
    SPIKE_RUN_VERSION_PATTERN,
    all_fenced_blocks,
    fenced_blocks,
    h2_section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from microcks_pin import (
    IMAGE_KEYS,
    PIN_TAG,
    VERSION_PATTERN,
    parse_pin,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
TOOLS_FILE = SKILL_DIR / "references" / "tool-detection.md"
SPIKE_REPORT = REPO_ROOT / "docs" / "spikes" / "microcks-runtime-spike.md"

STACK_KEYS = ["spring-boot", "node", "go", "dotnet"]
STACKS = [*STACK_KEYS, "cli", "container-runtime"]
PROFILE_DIR = PLUGIN_ROOT / "knowledge" / "test-stack-profiles"
# Frontend and Python profiles that have no Testcontainers module row.
KEYS_WITHOUT_A_MODULE_ROW = {"django", "react", "vue", "ssr-htmx"}
CONTAINER_RUNTIME_STACK = "container-runtime"
CLI_STACK = "cli"
ROW_COLUMNS = [
    "Tool",
    "Detect command",
    "Install (macOS)",
    "Install (Linux)",
    "Install (Windows)",
]
MAX_TIMEOUT_SECONDS = 600
# Detect commands read local files or ask a local daemon. A `go` command can
# download a toolchain or a module, so it is not on this list.
OFFLINE_DETECT_PROGRAMS = {"grep", "npm", "microcks", "docker"}

# Commands that install software: a fenced block holding one would run it.
INSTALL_COMMAND_PATTERN = re.compile(
    r"\b(?:brew|apt|apt-get|dnf|yum|winget|choco|scoop)\s+install\b"
    r"|\bnpm\s+(?:install|i)\b"
    r"|\bgo\s+get\b"
    r"|\bdotnet\s+add\b"
    r"|\bpip3?\s+install\b"
)
TIMEOUT_PATTERN = re.compile(r"(\d+) seconds")


@pytest.fixture(scope="module")
def tools_text() -> str:
    return TOOLS_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def skill_text() -> str:
    return SKILL_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def table(tools_text) -> list[dict[str, str]]:
    return table_rows(h2_section(tools_text, "Tools"))


def install_commands_in_fences(text: str) -> list[str]:
    """Lines inside any fenced block (tagged or not) that install software."""
    return [
        line.strip()
        for block in all_fenced_blocks(text)
        for line in block.splitlines()
        if INSTALL_COMMAND_PATTERN.search(line)
    ]


def test_table_holds_one_row_per_stack_in_order(table):
    assert [row["Stack"] for row in table] == STACKS


def test_each_row_has_a_tool_a_detect_command_and_each_install_command(table):
    empty = {
        row["Stack"]: [col for col in ROW_COLUMNS if not row[col]] for row in table
    }
    assert {stack: cols for stack, cols in empty.items() if cols} == {}


# contract-pin: command: preflight detect commands named by the plan
def test_container_runtime_and_cli_rows_detect_with_the_documented_commands(table):
    detect = {row["Stack"]: row["Detect command"] for row in table}
    assert detect[CONTAINER_RUNTIME_STACK] == "`docker info`"
    assert detect[CLI_STACK] == "`microcks version`"


def profile_keys() -> set[str]:
    """Stack keys named by the profile files, minus the BDD reference file."""
    return {path.stem for path in PROFILE_DIR.glob("*.md")} - {"bdd-frameworks"}


def stack_detection_keys(tools_text: str) -> list[str]:
    """Keys in the first column of the Stack detection table, backticks removed."""
    rows = table_rows(h2_section(tools_text, "Stack detection"))
    return [row["Key"].strip("`") for row in rows]


def test_module_rows_are_keyed_on_test_stack_profile_files(table):
    keys = [row["Stack"] for row in table if row["Stack"] in STACK_KEYS]
    assert keys == STACK_KEYS
    assert set(keys) <= profile_keys()


def test_stack_detection_maps_a_manifest_to_each_module_row_key(tools_text):
    assert stack_detection_keys(tools_text) == STACK_KEYS
    rows = table_rows(h2_section(tools_text, "Stack detection"))
    assert [row["Key"] for row in rows if not row["Manifest signal"]] == []


def profile_key_drift(keys: set[str]) -> set[str]:
    """The keys that are in `keys` or in the documented set, but not in both:
    a profile with no module row and no mention, or a mention with no profile."""
    return keys ^ (set(STACK_KEYS) | KEYS_WITHOUT_A_MODULE_ROW)


def test_every_profile_key_has_a_module_row_or_is_named_as_without_one():
    assert profile_key_drift(profile_keys()) == set()


def test_profile_key_scan_flags_a_profile_the_table_does_not_know():
    assert profile_key_drift(profile_keys() | {"rails"}) == {"rails"}


def test_profile_key_scan_flags_a_documented_key_that_has_no_profile():
    assert profile_key_drift(profile_keys() - {"go"}) == {"go"}


# contract-pin: path: the skill never links the maintainer spike report
def test_skill_directory_does_not_cite_the_spike_report():
    holders = [
        path.name
        for path in sorted(SKILL_DIR.rglob("*.md"))
        if "spikes/" in path.read_text(encoding="utf-8")
    ]
    assert holders == []


def detect_program(command: str) -> str:
    """The program a detect cell runs: its first word, backticks removed."""
    return command.strip("`").split()[0]


def test_detect_commands_run_only_programs_that_download_nothing(table):
    programs = {row["Stack"]: detect_program(row["Detect command"]) for row in table}
    outside = {s: p for s, p in programs.items() if p not in OFFLINE_DETECT_PROGRAMS}
    assert outside == {}


# contract-pin: command: the go detect command reads go.mod with grep
def test_go_detect_command_reads_go_mod_with_grep(table):
    go = next(row for row in table if row["Stack"] == "go")
    assert go["Detect command"] == (
        "`grep -rl microcks.io/testcontainers-go --include=go.mod .`"
    )


def test_detect_program_reads_the_first_word_of_a_cell():
    assert detect_program("`go list -m x`") == "go"


def test_skill_has_no_fenced_block_that_installs_software(skill_text):
    assert install_commands_in_fences(skill_text) == []


def test_reference_has_no_fenced_block_that_installs_software(tools_text):
    assert install_commands_in_fences(tools_text) == []


@pytest.mark.parametrize(
    ("opener", "closer"),
    [
        ("```bash", "```"),
        ("```", "```"),
        ("```text", "```"),
        ("```microcks-pin", "```"),
        ("  ```sh", "  ```"),
        ("~~~", "~~~"),
        ("````yaml", "````"),
    ],
    ids=lambda fence: fence.strip() or "untagged",
)
def test_install_scan_flags_a_command_in_any_fenced_block(opener, closer):
    text = f"prose\n{opener}\nbrew install microcks/tap/microcks\n{closer}\n"
    assert install_commands_in_fences(text) == ["brew install microcks/tap/microcks"]


def test_install_scan_ignores_a_command_in_a_table_cell():
    text = "| a |\n| --- |\n| `npm install x` |\n"
    assert install_commands_in_fences(text) == []


def test_pin_block_names_a_version_and_the_images_that_use_it(tools_text):
    pin = parse_pin(tools_text)
    assert VERSION_PATTERN.fullmatch(pin["version"])


def test_each_pinned_image_has_its_own_digest(tools_text):
    pin = parse_pin(tools_text)
    digests = [pin[key].rpartition("@")[2] for key in sorted(IMAGE_KEYS)]
    assert len(set(digests)) == len(IMAGE_KEYS)


PIN_READER_COMMAND = re.compile(
    r'^python3 "\$\{CLAUDE_PLUGIN_ROOT\}/([^"]+microcks_pin\.py)" '
    r'"\$\{CLAUDE_PLUGIN_ROOT\}/([^"]+)"$',
    re.MULTILINE,
)


# contract-pin: command: the command that reads the pin with the shipped script
def test_reference_tells_the_agent_to_read_the_pin_with_the_shipped_script(tools_text):
    commands = PIN_READER_COMMAND.findall("\n".join(fenced_blocks(tools_text, "bash")))
    assert [(PLUGIN_ROOT / script).is_file() for script, _ in commands] == [True]
    assert [(PLUGIN_ROOT / target) for _, target in commands] == [TOOLS_FILE]


def test_pin_block_is_the_only_pin_block_in_the_skill_directory():
    holders = [
        path.name
        for path in sorted(SKILL_DIR.rglob("*.md"))
        if fenced_blocks(path.read_text(encoding="utf-8"), PIN_TAG)
    ]
    assert holders == [TOOLS_FILE.name]


def test_spike_report_ran_the_pinned_version(tools_text):
    report = SPIKE_REPORT.read_text(encoding="utf-8")
    versions = SPIKE_RUN_VERSION_PATTERN.findall(report)
    assert versions == [parse_pin(tools_text)["version"]]


def test_timeout_is_a_bounded_number_of_seconds(tools_text):
    found = TIMEOUT_PATTERN.findall(h2_section(tools_text, "Progress and timeout"))
    seconds = [int(n) for n in found]
    assert seconds
    assert all(0 < n <= MAX_TIMEOUT_SECONDS for n in seconds)
