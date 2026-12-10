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


# --- references/tool-stacks.md: the REST tool for each stack and test type ---

TOOL_STACKS_FILE = SKILL_DIR / "references" / "tool-stacks.md"
REST_PROFILE_FILE = SKILL_DIR / "references" / "profiles" / "rest.md"
# `go` and every other stack with no section use the `cli` section.
TOOL_STACK_KEYS = ["spring-boot", "node", "dotnet", "cli"]
TOOL_STACK_COLUMNS = [
    "Test type",
    "Tool",
    "Role",
    "Pin",
    "Install",
    "Mark",
    "Evidence",
]
SUGGESTED, ALTERNATIVE = "suggested", "alternative"
VERIFIED, UNVERIFIED = "verified", "unverified"
CODE_SPAN = re.compile(r"`([^`]+)`")
USE_INSTEAD = re.compile(r"\bUse (\S+)$")
PIN_VERSION = re.compile(r"\d+\.\d+\.\d+")


def rest_test_types() -> list[str]:
    """The REST profile's test types that gate a merge, so that need a tool."""
    rows = table_rows(
        h2_section(REST_PROFILE_FILE.read_text(encoding="utf-8"), "Test types")
    )
    return [row["Test type"] for row in rows if row["Gating"] == "pre-merge"]


def tool_stack_rows(text: str) -> dict[str, list[dict[str, str]]]:
    """The rows of each stack's section of `text`, keyed by stack key."""
    return {key: table_rows(h2_section(text, key)) for key in TOOL_STACK_KEYS}


def row_problems(row: dict[str, str], suggested_tools: set[str]) -> list[str]:
    """Why one stack row is not complete. `suggested_tools` are the tools the
    same stack suggests for the row's test type."""
    if list(row) != TOOL_STACK_COLUMNS:
        return [f"columns are {list(row)}"]
    problems = [f"{col} is empty" for col in TOOL_STACK_COLUMNS if not row[col]]
    if row["Role"] not in {SUGGESTED, ALTERNATIVE}:
        problems.append(f"role {row['Role']!r} is not suggested or alternative")
    if row["Pin"] not in row["Install"]:
        problems.append("install command does not hold the pin")
    if row["Mark"] not in {VERIFIED, UNVERIFIED}:
        problems.append(f"mark {row['Mark']!r} is not verified or unverified")
    if not CODE_SPAN.search(row["Evidence"]):
        problems.append(f"{row['Mark']} row quotes no output")
    if row["Mark"] == UNVERIFIED:
        named = USE_INSTEAD.search(row["Evidence"].rstrip("."))
        if not named or named.group(1) not in suggested_tools:
            problems.append("unverified row does not name the suggested tool to use")
    return problems


def tool_stack_problems(text: str) -> list[str]:
    """Why `text` is not a complete tool-stacks table. Empty when each stack key
    has a section, each section has a row per REST test type, each type has one
    verified suggested tool, and each row is complete."""
    problems = []
    for key, rows in tool_stack_rows(text).items():
        if not rows:
            problems.append(f"{key}: no rows")
        for test_type in rest_test_types():
            of_type = [r for r in rows if r.get("Test type") == test_type]
            suggested = [r for r in of_type if r.get("Role") == SUGGESTED]
            if len(suggested) != 1:
                problems.append(f"{key}/{test_type}: {len(suggested)} suggested rows")
            elif suggested[0].get("Mark") != VERIFIED:
                problems.append(f"{key}/{test_type}: suggested tool is not verified")
            names = {r.get("Tool") for r in suggested}
            problems += [
                f"{key}/{test_type}/{r.get('Tool')}: {p}"
                for r in of_type
                for p in row_problems(r, names)
            ]
        known = set(rest_test_types())
        problems += [
            f"{key}: unknown test type {r.get('Test type')!r}"
            for r in rows
            if r.get("Test type") not in known
        ]
    return problems


def seeded(text: str, old: str, new: str) -> str:
    assert old in text, f"seed anchor missing: {old!r}"
    return text.replace(old, new, 1)


@pytest.fixture(scope="module")
def stacks_text() -> str:
    return TOOL_STACKS_FILE.read_text(encoding="utf-8")


def test_tool_stacks_is_complete(stacks_text):
    assert tool_stack_problems(stacks_text) == []


def test_tool_stacks_has_a_section_for_each_key_and_none_for_go(stacks_text):
    headings = re.findall(r"^## (\S+)$", stacks_text, re.MULTILINE)
    assert [h for h in headings if h in TOOL_STACK_KEYS] == TOOL_STACK_KEYS
    assert "go" not in headings


def test_tool_stack_keys_are_detection_keys_or_the_neutral_fallback(tools_text):
    detected = set(stack_detection_keys(tools_text))
    assert set(TOOL_STACK_KEYS) - detected == {CLI_STACK}
    assert detected - set(TOOL_STACK_KEYS) == {"go"}
    assert set(TOOL_STACK_KEYS) - {CLI_STACK} <= profile_keys()


def test_the_gating_rest_test_types_are_the_six_the_table_must_cover():
    assert rest_test_types() == [
        "Spec lint",
        "Breaking-change diff",
        "Provider conformance",
        "Provider fuzzing",
        "Consumer request validation",
        "Consumer tolerance",
    ]


def test_tool_stacks_has_no_fenced_block_that_installs_software(stacks_text):
    assert install_commands_in_fences(stacks_text) == []


WIREMOCK_EVIDENCE = (
    "Tolerant client: `ok: order o-1 x2 (widget)`. "
    "Strict client: `strict client rejects unknown field(s): note`."
)
SEEDED_BAD_STACKS = [
    pytest.param(
        WIREMOCK_EVIDENCE,
        "Both clients behave as expected.",
        "verified row quotes no output",
        id="verified-without-quoted-output",
    ),
    pytest.param(
        "| verified | " + WIREMOCK_EVIDENCE,
        "| unverified | " + WIREMOCK_EVIDENCE,
        "suggested tool is not verified",
        id="suggested-tool-unverified",
    ),
    pytest.param(
        "| 3.13.2 | `curl -O https://repo1.maven.org/maven2/org/wiremock/"
        "wiremock-standalone/3.13.2/wiremock-standalone-3.13.2.jar` |",
        "| 3.13.2 |  |",
        "Install is empty",
        id="empty-install",
    ),
    pytest.param(
        "| wiremock | suggested | 3.13.2 |",
        "| wiremock | suggested | 3.13.1 |",
        "install command does not hold the pin",
        id="pin-not-in-install",
    ),
    pytest.param("## cli\n", "## cli-gone\n", "cli: no rows", id="missing-stack"),
    pytest.param(
        "Use schemathesis.",
        "Use nothing.",
        "does not name the suggested tool",
        id="unverified-names-no-tool",
    ),
    pytest.param(
        "| dredd | alternative |",
        "| dredd | maybe |",
        "role 'maybe'",
        id="unknown-role",
    ),
    pytest.param(
        "| Consumer tolerance | wiremock |",
        "| Consumer toleranc | wiremock |",
        "unknown test type",
        id="unknown-test-type",
    ),
    pytest.param(
        "| redocly | alternative |",
        "| redocly | suggested |",
        "2 suggested rows",
        id="two-suggested-tools-for-one-type",
    ),
]


@pytest.mark.parametrize(("old", "new", "expected"), SEEDED_BAD_STACKS)
def test_the_tool_stacks_check_fails_on_a_seeded_bad_copy(
    stacks_text, old, new, expected
):
    problems = tool_stack_problems(seeded(stacks_text, old, new))
    assert any(expected in p for p in problems), problems


def rest_tool_pins(text: str) -> set[tuple[str, str]]:
    """Each `(tool, pin)` pair that the tool-stacks table names."""
    return {
        (row["Tool"], row["Pin"])
        for rows in tool_stack_rows(text).values()
        for row in rows
    }


def rest_pin_leaks(files: dict[str, str], pins: set[tuple[str, str]]) -> list[str]:
    """Names of the files in `files` that put a tool's pin on the same line as
    the tool's name. The Microcks pin rules do not cover these pins, so this
    scan keeps each one in tool-stacks.md alone."""
    return [
        name
        for name, text in sorted(files.items())
        for tool, pin in sorted(pins)
        if re.search(
            rf"(?<![\w-]){re.escape(tool)}(?![\w-])[^\n]*?(?<![\d.]){re.escape(pin)}(?!\d|\.\d)",
            text,
        )
    ]


def test_no_other_skill_file_names_a_rest_tool_with_its_pin(stacks_text):
    pins = rest_tool_pins(stacks_text)
    files = {
        path.relative_to(SKILL_DIR).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(SKILL_DIR.rglob("*.md"))
        if path != TOOL_STACKS_FILE
    }
    assert pins
    assert rest_pin_leaks(files, pins) == []


@pytest.mark.parametrize(
    ("text", "leaks"),
    [
        ("Run spectral 6.17.1 on the spec.", ["f.md"]),
        ("Install schemathesis==4.35.3.", ["f.md"]),
        ("Run spectral on the spec.", []),
        ("Run spectral 6.17.10 on the spec.", []),
    ],
)
def test_the_rest_pin_scan_flags_a_tool_named_with_its_pin(stacks_text, text, leaks):
    assert rest_pin_leaks({"f.md": text}, rest_tool_pins(stacks_text)) == leaks
