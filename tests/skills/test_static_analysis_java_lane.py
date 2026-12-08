"""#810 — the Java lane of /build's static self-heal pass and PMD's Tier 1
/code-review registration.

This file guards only the Java tool facts: the diagnostic-only lane row in
tool-configs.md's Build-time lanes registry, the Tier 1 PMD entry (native
SARIF, language-conditional), ruleset resolution, the shipped
quickstart-wrapping default ruleset, the language-setup Java section, and
the warn-only dev-setup presence check. The mechanism itself (scoping, fix
loop, caps, ladder) is #811's and is guarded by
test_build_static_self_heal.py.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    REPO_ROOT,
    grep,
    section_outside_code,
)

SAI_ROOT = PLUGIN_ROOT / "skills" / "static-analysis-integration"
TOOL_CONFIGS = SAI_ROOT / "references" / "tool-configs.md"
LANGUAGE_SETUP = SAI_ROOT / "references" / "language-setup.md"
SAI_SKILL = SAI_ROOT / "SKILL.md"
DEFAULT_RULESET = SAI_ROOT / "rulesets" / "pmd-quickstart.xml"
DEV_SETUP = REPO_ROOT / "scripts" / "dev-setup.sh"

PMD_NS = "http://pmd.sourceforge.net/ruleset/2.0.0"

GENERATED_OUTPUT_DIRS = ("target", "build", "out", ".gradle")


def _java_lane() -> str:
    return section_outside_code(
        TOOL_CONFIGS.read_text(),
        r"^### Java lane",
        boundary_pattern=r"^#{1,3} ",
        include_start_line=True,
    )


def _pmd_tier1_entry() -> str:
    return section_outside_code(
        TOOL_CONFIGS.read_text(),
        r"^### pmd",
        boundary_pattern=r"^#{1,3} [^#]",
        include_start_line=True,
    )


def _java_guide_section() -> str:
    return section_outside_code(
        LANGUAGE_SETUP.read_text(),
        r"^## Java$",
        boundary_pattern=r"^## ",
        include_start_line=True,
    )


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


# --- Build-time lanes registry: the Java row


def test_java_lane_invocation_is_scoped_via_file_list_json():
    lane = _java_lane()
    text = TOOL_CONFIGS.read_text()
    java_start = text.index("### Java lane")
    java_block = text[java_start:]
    for fragment in ("pmd check", "--file-list", "-f json", "--no-progress"):
        assert fragment in java_block, f"Java lane invocation missing: {fragment}"
    assert lane  # section extraction sanity


def test_java_lane_probes_repo_local_install_before_path():
    lane = _java_lane()
    assert ".pmd/" in lane
    assert "command -v pmd" in lane
    assert lane.index(".pmd/") < lane.index("command -v pmd")


def test_java_lane_provider_list_is_pmd_then_checkstyle():
    lane = _java_lane()
    assert "checkstyle" in lane
    assert lane.lower().index("pmd") < lane.lower().index("checkstyle")


# --- Tier 1 /code-review entry


def test_tool_configs_has_a_tier1_pmd_entry_with_native_sarif():
    entry = _pmd_tier1_entry()
    assert entry, "no `### pmd` Tier 1 entry in tool-configs.md"
    text = TOOL_CONFIGS.read_text()
    pmd_start = text.index("### pmd")
    tier2_start = text.index("## Tier 2")
    assert pmd_start < tier2_start, "pmd entry must sit in the Tier 1 section"
    entry_block = text[pmd_start:tier2_start]
    for fragment in ("pmd check", "-f sarif", "--no-progress"):
        assert fragment in entry_block, f"pmd SARIF invocation missing: {fragment}"


def test_tier1_pmd_entry_needs_no_adapter():
    assert grep(r"\*\*Adapter\*\*: none", _pmd_tier1_entry())


def test_tier1_pmd_detection_is_repo_local_first():
    entry = _pmd_tier1_entry()
    assert ".pmd/" in entry
    assert "command -v pmd" in entry
    assert entry.index(".pmd/") < entry.index("command -v pmd")


INSTALLER_CALL = r"\$\{CLAUDE_PLUGIN_ROOT\}/(scripts/install-java-static-analysis\.py)"


def _cited_installer_exists(text: str) -> bool:
    cited = re.search(INSTALLER_CALL, text)
    return cited is not None and (PLUGIN_ROOT / cited.group(1)).is_file()


def test_tier1_pmd_install_hint_cites_an_installer_script_that_exists():
    assert _cited_installer_exists(_pmd_tier1_entry())


def test_skill_tier1_table_lists_pmd():
    tier1 = section_outside_code(
        SAI_SKILL.read_text(),
        r"^### Tier 1",
        boundary_pattern=r"^### ",
        include_start_line=True,
    )
    assert grep(r"^\| pmd \|", tier1), "SKILL.md Tier 1 table has no pmd row"
    assert "sarif" in tier1.lower()


# --- Ruleset resolution


def test_default_ruleset_ships_with_the_plugin():
    assert DEFAULT_RULESET.is_file(), f"missing shipped ruleset: {DEFAULT_RULESET}"


def test_default_ruleset_wraps_pmd_quickstart():
    root = ET.parse(DEFAULT_RULESET).getroot()
    assert root.tag == f"{{{PMD_NS}}}ruleset"
    refs = [rule.get("ref") for rule in root.findall(f"{{{PMD_NS}}}rule")]
    assert refs == ["rulesets/java/quickstart.xml"]


def test_default_ruleset_excludes_generated_output_dirs():
    root = ET.parse(DEFAULT_RULESET).getroot()
    patterns = [
        (node.text or "").strip()
        for node in root.findall(f"{{{PMD_NS}}}exclude-pattern")
    ]
    for directory in GENERATED_OUTPUT_DIRS:
        escaped = directory.replace(".", r"\.")
        assert any(f"/{escaped}/" in p for p in patterns), (
            f"no exclude-pattern for {directory}/ in {patterns}"
        )


def _pmd_launcher():
    for launcher in (REPO_ROOT / ".pmd").glob("pmd-bin-*/bin/pmd"):
        if os.access(launcher, os.X_OK):
            return str(launcher)
    return shutil.which("pmd")


@pytest.mark.skipif(
    _pmd_launcher() is None or shutil.which("java") is None,
    reason="pmd (repo-local or PATH) and java are required for the fixture walk",
)
def test_full_repo_walk_reports_nothing_from_excluded_dirs(tmp_path):
    """A copied source under target/ produces no findings; the same source
    under src/ still does — proving the excludes trim noise, not rules."""
    violation = (
        "public class Sample {\n"
        "    public void run() {\n"
        "        try {\n"
        '            System.out.println("x");\n'
        "        } catch (Exception e) {\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "Sample.java").write_text(violation)
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "Sample.java").write_text(violation)

    result = subprocess.run(
        [
            _pmd_launcher(),
            "check",
            "-d",
            str(tmp_path),
            "-R",
            str(DEFAULT_RULESET),
            "-f",
            "json",
            "--no-progress",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode in (0, 4), result.stderr
    report = json.loads(result.stdout)
    files_with_findings = [
        entry["filename"] for entry in report.get("files", []) if entry["violations"]
    ]
    assert not any(f"{os.sep}target{os.sep}" in name for name in files_with_findings), (
        f"excluded dir leaked findings: {files_with_findings}"
    )
    assert any(f"{os.sep}src{os.sep}" in name for name in files_with_findings), (
        "fixture violation under src/ did not fire — excludes test is vacuous"
    )


# --- Per-language setup guide: the Java section


def test_java_guide_section_is_registered():
    guide = _java_guide_section()
    assert guide
    assert "No lane registered" not in guide


def test_java_guide_install_step_cites_an_installer_script_that_exists():
    guide = _java_guide_section()
    installer = PLUGIN_ROOT / "scripts" / "install-java-static-analysis.py"
    assert _cited_installer_exists(guide)
    assert ".pmd/" in guide
    assert ".pmd" in installer.read_text()


def test_java_guide_names_a_project_init_skill_that_exists():
    assert "/project-init" in _java_guide_section()
    assert (PLUGIN_ROOT / "skills" / "project-init" / "SKILL.md").is_file()


# --- dev-setup.sh presence check


TOOL_PROBE_LIB = REPO_ROOT / "scripts" / "lib" / "tool-probe.sh"


def _dev_setup_pmd_block() -> str:
    """The pmd verification block in dev-setup.sh.

    Located by its `optional_tool "pmd"` call, not by the old
    `if command -v pmd ... fi` shape. dev-setup.sh no longer verifies ANY tool
    with `command -v`: that answers "does a file with this name exist" rather
    than "does this tool work", and it let a fatally-broken semgrep report a
    green check. Verification now runs the tool via scripts/lib/tool-probe.sh.

    The two properties this guard exists for are unchanged: pmd's absence is
    warn-only, and the message names the installer.
    """
    text = DEV_SETUP.read_text()
    match = re.search(
        r'^optional_tool "pmd" .*?(?=\n\n)', text, re.MULTILINE | re.DOTALL
    )
    assert match, "dev-setup.sh has no pmd verification"
    return match.group(0)


def test_dev_setup_pmd_check_is_warn_only():
    """Behavioral, not textual: an absent pmd must not fail the run.

    The previous version of this test read the script and asserted the block
    contained no `note_failure`. That worked while the check was inline, but
    the severity now lives in the shared probe helper, so reading dev-setup.sh
    can no longer see it. Running it can.
    """
    script = (
        f'. "{TOOL_PROBE_LIB}"; '
        'optional_tool "pmd" "install it if you need Java" '
        "dev-team-absent-pmd --version; "
        'printf "FAILURES=%s\\n" "$FAILURES"'
    )
    result = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False
    )
    assert "FAILURES=0" in result.stdout, result.stdout + result.stderr
    assert "not found" in result.stdout


def test_dev_setup_pmd_probe_accepts_both_version_flag_spellings():
    """PMD 7 spells it `--version`; PMD 6 spells it `-version`.

    Now that the check RUNS pmd, probing only one spelling would report a
    working PMD 6 as broken — the mirror image of the bug that motivated the
    runtime probe. Both spellings must appear in the probe command.
    """
    block = _dev_setup_pmd_block()
    assert "--version" in block
    # `"-version" in block` would be VACUOUS — it is a substring of
    # "--version", so that assertion passes even when only the 7.x spelling is
    # probed, and could never fail. Require a `-version` NOT preceded by
    # another dash.
    assert re.search(r"(?<!-)-version", block), block


def test_dev_setup_pmd_check_names_the_installer():
    assert (
        "plugins/dev-team/scripts/install-java-static-analysis.py"
        in _dev_setup_pmd_block()
    )


# contract-pin: schema-field: Java row of the Build-time lanes registry in tool-configs.md that /build's static self-heal pass reads
def test_java_lane_is_registered_and_diagnostic_only():
    lane = _flat(_java_lane())
    assert "No lane registered" not in lane
    assert "diagnostic-only" in lane
    assert "`*.java`" in lane


# contract-pin: schema-field: autofix slot of the Java row of the Build-time lanes registry in tool-configs.md that /build's static self-heal pass reads
def test_java_lane_has_no_autofix_slot():
    lane = _flat(_java_lane()).lower()
    assert "autofix" in lane
    assert "none" in lane


# contract-pin: command: pmd check exit code 4, which the Java lane records as findings, not failure
def test_java_lane_records_exit_code_4_as_findings_not_failure():
    lane = _flat(_java_lane()).lower()
    assert "exit code 4" in lane or "exits 0 on clean, 4" in lane
    assert "4" in lane


# contract-pin: schema-field: SARIF output of Checkstyle 10.3, which the Tier 1 /code-review path parses
def test_checkstyle_qualification_is_recorded_as_tier1_native_sarif():
    lane = _flat(_java_lane())
    assert "10.3" in lane
    assert "SARIF" in lane


# contract-pin: command: SpotBugs, the bytecode tool kept out of the per-step lane of /build's static self-heal pass
def test_spotbugs_stays_out_of_the_per_step_lane():
    lane = _flat(_java_lane())
    assert "SpotBugs" in lane
    assert "bytecode" in lane


# contract-pin: path: .java extension gating the Tier 1 pmd entry that /code-review reads
def test_tier1_pmd_entry_is_language_conditional():
    entry = _flat(_pmd_tier1_entry())
    assert ".java" in entry
    assert "only when" in entry.lower() or "language-conditional" in entry.lower()


# contract-pin: path: pmd-ruleset.xml in the user's project, resolved ahead of the shipped quickstart ruleset by both pmd invocations
def test_ruleset_resolution_is_documented_and_shared_by_both_invocations():
    entry = _flat(TOOL_CONFIGS.read_text())
    assert "pmd-ruleset.xml" in entry
    assert "quickstart" in entry
    assert "both" in entry.lower()


# contract-pin: schema-field: exclude-pattern element PMD reads in a custom pmd-ruleset.xml
def test_custom_rulesets_carry_their_own_excludes():
    text = _flat(TOOL_CONFIGS.read_text()).lower()
    assert "exclude-pattern" in text
    assert "their own" in text or "its own" in text


# contract-pin: command: PMD, the tool scripts/install-java-static-analysis.py installs and the Java lane runs diagnostic-only
def test_java_guide_covers_tools_and_roles():
    guide = _flat(_java_guide_section())
    assert "PMD" in guide
    assert "diagnostic-only" in guide


# contract-pin: path: pmd-ruleset.xml in the user's project, which PMD reads as its ruleset
def test_java_guide_covers_configuration():
    assert "pmd-ruleset.xml" in _java_guide_section()


# contract-pin: command: command -v pmd and --version, the probes the guide tells the agent to run
def test_java_guide_covers_verification_probes():
    guide = _java_guide_section()
    assert "command -v pmd" in guide
    assert "--version" in guide


# contract-pin: command: DEV_TEAM_STATIC_SELF_HEAL=off, the opt-out /build's static self-heal pass honors
def test_java_guide_covers_opt_out():
    assert "DEV_TEAM_STATIC_SELF_HEAL=off" in _java_guide_section()


# contract-pin: command: checkstyle and SpotBugs, the alternative providers the guide lists beside the Java row of the Build-time lanes registry that /build's static self-heal pass reads
def test_java_guide_covers_recognized_providers():
    guide = _flat(_java_guide_section())
    assert "checkstyle" in guide
    assert "SpotBugs" in guide
