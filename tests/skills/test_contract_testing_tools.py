"""Structure of contract-testing/references/tool-detection.md: the tool table,
the timeout, and the single Microcks version pin. No test starts a container
or a network call."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import (
    IMAGE_KEYS,
    IMAGE_REGISTRY,
    PIN_TAG,
    PLUGIN_ROOT,
    REPO_ROOT,
    RUN_VERSION_PATTERN,
    all_fenced_blocks,
    fenced_blocks,
    h2_section,
    parse_pin,
    table_rows,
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
MAINTAINER_ONLY_PHRASES = ["To bump the pin", "docker buildx", "docs/spikes"]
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
MICROCKS_IMAGE_PATTERN = re.compile(r"microcks-uber[\w-]*:[\w.-]*\w")
VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+")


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


def pin_leaks(text: str, pin: dict[str, str]) -> list[str]:
    """The pinned version and each Microcks image reference that `text` names
    outside its `microcks-pin` block."""
    for body in fenced_blocks(text, PIN_TAG):
        text = text.replace(body, "")
    leaks = [ref for ref in MICROCKS_IMAGE_PATTERN.findall(text)]
    if re.search(rf"(?<![\w.]){re.escape(pin['version'])}(?![\w.])", text):
        leaks.append(pin["version"])
    return leaks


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


def test_every_profile_key_has_a_module_row_or_is_named_as_without_one():
    assert profile_keys() == set(STACK_KEYS) | KEYS_WITHOUT_A_MODULE_ROW


def test_profile_key_scan_flags_a_key_the_table_does_not_know():
    unknown = (profile_keys() | {"rails"}) - (
        set(STACK_KEYS) | KEYS_WITHOUT_A_MODULE_ROW
    )
    assert unknown == {"rails"}


def test_tool_reference_holds_no_maintainer_only_step(tools_text):
    assert [p for p in MAINTAINER_ONLY_PHRASES if p in tools_text] == []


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
    assert [key for key in IMAGE_KEYS if not pin[key].startswith(IMAGE_REGISTRY)] == []


def test_each_pinned_image_has_its_own_digest(tools_text):
    pin = parse_pin(tools_text)
    digests = [pin[key].rpartition("@")[2] for key in sorted(IMAGE_KEYS)]
    assert len(set(digests)) == len(IMAGE_KEYS)


DIGEST = "@sha256:" + "ab12" * 16
GOOD_PIN = (
    "version: 1.16.0\n"
    f"uber: quay.io/microcks/microcks-uber:1.16.0{DIGEST}\n"
    f"uber-native: quay.io/microcks/microcks-uber:1.16.0-native{DIGEST}\n"
    f"async-minion: quay.io/microcks/microcks-uber-async-minion:1.16.0{DIGEST}"
)


def pin_text(block: str, copies: int = 1) -> str:
    return f"```{PIN_TAG}\n{block}\n```\n" * copies


PIN_CASES = [
    pytest.param(None, "found 0", id="no pin block"),
    pytest.param(
        pin_text(GOOD_PIN, copies=2),
        "found 2",
        id="two pin blocks",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("microcks-uber:1.16.0@", "microcks-uber:latest@")),
        "uber tag 'latest' does not match version",
        id="latest tag",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("1.16.0-native", "1.16.0")),
        "uber-native tag",
        id="native tag without suffix",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("uber:1.16.0@", "uber:1.16.0-native@", 1)),
        "uber tag",
        id="plain tag with the native suffix",
    ),
    pytest.param(
        pin_text(
            f"version: 1.16.0\nuber: quay.io/microcks/microcks-uber:1.16.0{DIGEST}"
        ),
        "keys",
        id="missing images",
    ),
    pytest.param(
        pin_text(GOOD_PIN + f"\nextra: quay.io/microcks/microcks-uber:1.16.0{DIGEST}"),
        "keys",
        id="extra key",
    ),
    pytest.param(
        pin_text(
            GOOD_PIN.replace("quay.io/microcks/microcks-uber:", "docker.io/x/uber:", 1)
        ),
        "uber image is not under",
        id="wrong registry",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace(DIGEST, "", 1)),
        "uber image has no digest",
        id="missing digest",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace(DIGEST, "@sha256:abc123", 1)),
        "uber digest is malformed",
        id="short digest",
    ),
    pytest.param(
        pin_text(
            GOOD_PIN.replace(DIGEST, DIGEST.upper().replace("SHA256", "sha256"), 1)
        ),
        "uber digest is malformed",
        id="uppercase digest",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace(DIGEST, "@md5:" + "ab" * 16, 1)),
        "uber digest is malformed",
        id="digest of another algorithm",
    ),
    pytest.param(
        pin_text(
            GOOD_PIN.replace(
                "quay.io/microcks/microcks-uber:", "quay.io/microcks/evil:", 1
            )
        ),
        "uber image 'evil' is not an allowed image",
        id="repository outside the allow-list",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("microcks-uber-async-minion:", "microcks-uber:", 1)),
        "async-minion image 'microcks-uber' is not an allowed image",
        id="repository allowed for another key",
    ),
]


@pytest.mark.parametrize(("text", "message_pattern"), PIN_CASES)
def test_pin_parser_rejects_a_pin_that_does_not_fit(text, message_pattern):
    with pytest.raises(ValueError, match=message_pattern):
        parse_pin(text if text is not None else "no block\n")


def test_pin_parser_accepts_a_matching_pin():
    assert parse_pin(pin_text(GOOD_PIN))["uber-native"].endswith(
        f"1.16.0-native{DIGEST}"
    )


def test_pin_block_is_the_only_pin_block_in_the_skill_directory():
    holders = [
        path.name
        for path in sorted(SKILL_DIR.rglob("*.md"))
        if fenced_blocks(path.read_text(encoding="utf-8"), PIN_TAG)
    ]
    assert holders == [TOOLS_FILE.name]


def test_no_skill_file_names_the_pinned_version_or_an_image_outside_the_pin(
    tools_text,
):
    pin = parse_pin(tools_text)
    leaks = {
        path.name: pin_leaks(path.read_text(encoding="utf-8"), pin)
        for path in sorted(SKILL_DIR.rglob("*.md"))
    }
    assert {name: found for name, found in leaks.items() if found} == {}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Run microcks-uber:1.16.0 now.", ["microcks-uber:1.16.0", "1.16.0"]),
        (
            "Use microcks-uber-async-minion:latest.",
            ["microcks-uber-async-minion:latest"],
        ),
        ("Microcks 1.16.0 is pinned.", ["1.16.0"]),
        ("Version 11.16.05 is not it.", []),
        ("No version here.", []),
        (f"```{PIN_TAG}\n{GOOD_PIN}\n```\n", []),
    ],
)
def test_pin_leak_scan_flags_a_version_or_image_outside_the_pin_block(text, expected):
    assert pin_leaks(text, {"version": "1.16.0"}) == expected


def test_spike_report_ran_the_pinned_version(tools_text):
    report = SPIKE_REPORT.read_text(encoding="utf-8")
    versions = RUN_VERSION_PATTERN.findall(report)
    assert versions == [parse_pin(tools_text)["version"]]


def test_timeout_is_a_bounded_number_of_seconds(tools_text):
    found = TIMEOUT_PATTERN.findall(h2_section(tools_text, "Progress and timeout"))
    seconds = [int(n) for n in found]
    assert seconds
    assert all(0 < n <= MAX_TIMEOUT_SECONDS for n in seconds)
