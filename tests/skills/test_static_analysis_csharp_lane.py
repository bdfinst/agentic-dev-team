"""The C# static-analysis lane: `dotnet format` is the build-time lane's
autofix slot, the Roslyn ErrorLog SARIF exported by the same `dotnet build`
that confirms GREEN is its diagnostic slot, and that ErrorLog is also a
Tier 1 `/code-review` source. Both ride the .NET SDK — no extra tool
install. Content guards over the two reference docs the lane registration
fills: static-analysis-integration's tool-configs.md (Tier 1 entry +
Build-time lanes row) and language-setup.md (C# section).
"""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT, grep, section_outside_code

REFERENCES = PLUGIN_ROOT / "skills" / "static-analysis-integration" / "references"
TOOL_CONFIGS = REFERENCES / "tool-configs.md"
LANGUAGE_SETUP = REFERENCES / "language-setup.md"

INSTALL_HINT = (
    "dotnet — .NET SDK (C# build, format, ErrorLog SARIF). "
    "install: https://dotnet.microsoft.com/download"
)
ERRORLOG_FLAG = "/p:ErrorLog=results.sarif,version=2.1"


def _tier1_roslyn_section() -> str:
    tier1 = section_outside_code(
        TOOL_CONFIGS.read_text(),
        r"^## Tier 1",
        boundary_pattern=r"^## ",
        include_start_line=True,
    )
    return section_outside_code(
        tier1,
        r"^### Roslyn ErrorLog",
        boundary_pattern=r"^### ",
        include_start_line=True,
    )


def _csharp_lane() -> str:
    registry = section_outside_code(
        TOOL_CONFIGS.read_text(),
        r"^## Build-time lanes",
        boundary_pattern=r"^## ",
        include_start_line=True,
    )
    return section_outside_code(
        registry,
        r"^### C\# lane",
        boundary_pattern=r"^### ",
        include_start_line=True,
    )


def _guide_csharp_section() -> str:
    return section_outside_code(
        LANGUAGE_SETUP.read_text(),
        r"^## C\#$",
        boundary_pattern=r"^## ",
        include_start_line=True,
    )


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


# --- Build-time lanes registry: the C# lane row (tool-configs.md)


def test_csharp_lane_is_registered():
    lane = _csharp_lane()
    assert "No lane registered" not in lane
    assert len(lane.splitlines()) > 3, "C# lane row looks empty"


# contract-pin: command: command -v dotnet probe run by the shell
def test_csharp_lane_covers_cs_files_with_the_sdk_probe():
    lane = _csharp_lane()
    assert "`.cs`" in lane
    assert "command -v dotnet" in lane


def test_fix_pass_runs_whitespace_and_style_at_every_checkpoint():
    lane = _csharp_lane()
    assert grep(r"dotnet format whitespace .*--include", lane)
    assert grep(r"dotnet format style .*--include", lane)
    assert "every checkpoint" in _flat(lane)


def test_analyzers_subcommand_defers_to_the_slice_boundary_checkpoint():
    lane = _csharp_lane()
    assert grep(r"dotnet format analyzers .*--include", lane)
    assert "slice-boundary" in _flat(lane)


# contract-pin: command: dotnet format --verify-no-changes invocation
def test_verify_pass_uses_the_tools_diagnose_only_mode():
    assert "--verify-no-changes" in _csharp_lane()


# contract-pin: command: safety gate: never run dotnet format with an empty --include list, which formats the whole project
def test_lane_is_never_invoked_with_an_empty_include_list():
    assert "Never invoke with an empty `--include` list" in _flat(_csharp_lane())


# contract-pin: command: dotnet format <project-or-solution> invocation
def test_format_operates_on_a_project_or_solution_not_bare_paths():
    lane = _csharp_lane()
    assert "MSBuild project or solution" in _flat(lane)
    assert "<project-or-solution>" in lane


# contract-pin: command: dotnet format --severity warn invocation
def test_severity_honors_the_projects_editorconfig_at_default_warn():
    lane = _csharp_lane()
    assert ".editorconfig" in lane
    assert "--severity warn" in lane


def test_lane_points_to_a_mechanism_reference_that_exists():
    refs = re.findall(
        r"\$\{CLAUDE_PLUGIN_ROOT\}/(skills/[^\s`]*static-self-heal\.md)", _csharp_lane()
    )
    assert refs, "C# lane names no static-self-heal.md path"
    assert all((PLUGIN_ROOT / ref).is_file() for ref in refs), refs


# --- Tier 1: Roslyn ErrorLog as a native-SARIF /code-review source


def test_tier1_registers_roslyn_errorlog_for_csharp():
    section = _tier1_roslyn_section()
    assert section, "no Roslyn ErrorLog subsection under Tier 1"
    assert "C#" in section


def test_errorlog_rides_the_existing_build_invocation():
    section = _tier1_roslyn_section()
    assert ERRORLOG_FLAG in section
    assert "dotnet build" in section


def test_errorlog_is_native_sarif_with_no_adapter():
    assert grep(r"\*\*Adapter\*\*: none", _tier1_roslyn_section())


def test_missing_sdk_degrades_with_the_standard_install_hint():
    section = _tier1_roslyn_section()
    assert INSTALL_HINT in section
    assert "command -v dotnet" in section


# --- per-language setup guide: C# section (language-setup.md)


def test_guide_csharp_section_is_filled_in():
    section = _guide_csharp_section()
    assert "No lane registered" not in section
    assert len(section.splitlines()) > 3, "guide C# section looks empty"


# contract-pin: command: command -v dotnet probe run by the shell
def test_guide_gives_the_detection_probe():
    assert "command -v dotnet" in _guide_csharp_section()


def test_guide_points_to_a_project_init_skill_that_exists():
    commands = re.findall(r"`/([a-z][a-z-]*)`", _guide_csharp_section())
    assert "project-init" in commands
    assert (PLUGIN_ROOT / "skills" / "project-init" / "SKILL.md").is_file()


# contract-pin: command: dotnet build with the ErrorLog property that the C# lane runs for its diagnostic slot
def test_lane_diagnostic_slot_is_errorlog_from_dotnet_build():
    lane = _csharp_lane()
    assert "ErrorLog" in lane
    assert "dotnet build" in lane


# contract-pin: command: semgrep, the dedup-chain provider the ErrorLog SARIF needs no slot beside
def test_errorlog_dedup_note_names_semgrep():
    assert "semgrep" in _tier1_roslyn_section()


# contract-pin: command: dotnet format and the ErrorLog MSBuild property that the C# guide names
def test_guide_names_dotnet_format_and_errorlog():
    section = _guide_csharp_section()
    assert "dotnet format" in section
    assert "ErrorLog" in section


# contract-pin: command: git HEAD that /code-review compares a reusable same-commit SARIF against
def test_code_review_sarif_reuse_names_git_head():
    assert "HEAD" in _tier1_roslyn_section()


# contract-pin: command: DEV_TEAM_STATIC_SELF_HEAL=off env var that turns off the static self-heal pass
def test_guide_documents_the_opt_out_toggle():
    assert "DEV_TEAM_STATIC_SELF_HEAL=off" in _guide_csharp_section()


# contract-pin: path: .editorconfig that dotnet format reads in the user's project
def test_guide_lists_editorconfig_as_the_honored_config():
    assert ".editorconfig" in _guide_csharp_section()


# contract-pin: path: .csproj files in the user's project where third-party analyzers are referenced
def test_lane_names_csproj_as_where_analyzers_are_referenced():
    assert ".csproj" in _csharp_lane()


# contract-pin: path: .csproj files in the user's project where third-party analyzers are referenced
def test_guide_names_csproj_as_where_analyzers_are_referenced():
    assert ".csproj" in _guide_csharp_section()


# contract-pin: path: global.json in the user's project that pins the .NET SDK
def test_guide_repo_level_install_is_the_global_json_sdk_pin():
    assert "global.json" in _guide_csharp_section()


# contract-pin: path: Directory.Build.props and $(MSBuildProjectName) in the user's project that carry the ErrorLog path for multi-project solutions
def test_multi_project_gap_names_directory_build_props_and_msbuild_project_name():
    section = _tier1_roslyn_section()
    assert "Directory.Build.props" in section
    assert "$(MSBuildProjectName)" in section
