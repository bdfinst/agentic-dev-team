"""Text guards for the /refine-spec panel reference.

These tests read authored prose in `references/panel.md`. They show that a
dispatch rule is documented and cannot show that the model follows it at run
time. A required critic the model leaves out is caught at report time instead:
the roster lists it as `not run`.
"""

from __future__ import annotations

import re
import sys

import pytest
from skill_doc_helpers import (
    INVOCATION_RE,
    PLUGIN_ROOT,
    collapsed,
    fenced_blocks,
    flag_listed_in_help,
    h2_section,
    help_text,
)

SCRIPTS = PLUGIN_ROOT / "skills" / "refine-spec" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import panel_roster  # type: ignore[import-not-found]

SKILL = PLUGIN_ROOT / "skills" / "refine-spec" / "SKILL.md"
PANEL = PLUGIN_ROOT / "skills" / "refine-spec" / "references" / "panel.md"
EVERY_RUN = "Every run that passes intake"
_ROW_RE = re.compile(r"^\| `([a-z0-9-]+)` \| (.+?) \|$", re.MULTILINE)


def _panel() -> str:
    return PANEL.read_text(encoding="utf-8")


def _section(name: str) -> str:
    return collapsed(h2_section(_panel(), name))


def _roster_rows() -> dict[str, str]:
    return dict(_ROW_RE.findall(h2_section(_panel(), "Roster")))


def test_roster_table_names_no_required_critic_the_script_lacks() -> None:
    rows = _roster_rows()
    every_run = {name for name, runs in rows.items() if runs == EVERY_RUN}

    assert every_run == set(panel_roster.REQUIRED_PANELISTS)


def test_roster_says_a_required_critic_with_no_result_is_listed_not_run() -> None:
    assert re.search(
        r"required critic that has no result as `not run`", _section("Roster")
    )


def test_roster_says_all_four_required_critics_run_on_every_run() -> None:
    assert re.search(
        r"Dispatch all four on every run that passes intake", _section("Roster")
    )


def test_roster_says_the_ux_skip_comes_from_the_critic_not_the_dispatch() -> None:
    assert re.search(
        r"`plan-review-ux` can return a skip envelope when the spec has no "
        r"user-facing surface\. That skip comes from the critic and is not a "
        r"reason to leave it out of the dispatch",
        _section("Roster"),
    )


def test_panel_line_example_names_every_required_critic_and_the_dispatch_count() -> (
    None
):
    match = re.search(r"^Panel: .*$", h2_section(_panel(), "Panel line"), re.MULTILINE)

    assert match
    for critic in panel_roster.REQUIRED_PANELISTS:
        assert critic in match.group(0), critic
    assert f"Dispatching {len(panel_roster.REQUIRED_PANELISTS)} critics" in match.group(
        0
    )
    conditionals = (panel_roster.SECURITY_PANELIST, *panel_roster.GHERKIN_PANELISTS)
    for conditional in conditionals:
        assert f"{conditional} (no " in match.group(0), conditional


def test_panel_line_rule_names_skips_with_reasons_and_counts_only_dispatches() -> None:
    line = _section("Panel line")

    assert re.search(
        r"Name each skipped conditional panelist and its reason under `Skips`", line
    )
    assert re.search(r"The count covers the panelists you dispatch", line)


def test_dispatch_runs_the_panel_in_parallel_in_one_message() -> None:
    assert re.search(
        r"Dispatch every panelist of a run in one message, so they run in parallel",
        _section("Dispatch"),
    )


def test_dispatch_passes_no_panelist_output_to_another_panelist() -> None:
    assert re.search(
        r"Pass no panelist's output to another panelist", _section("Dispatch")
    )


def test_prompt_composition_command_takes_the_panelist_as_an_argument() -> None:
    assert 'compose_prompt.py" --panelist <panelist> --work-dir D' in _section("Prompt")


SECURITY_SURFACES = (
    "authentication",
    "authorization",
    "personal data",
    "secrets",
    "cryptography",
    "an external integration",
    "a new API surface",
)


def _subsection(title: str) -> str:
    """The `### <title>` part of the Conditional panelists section."""
    text = h2_section(_panel(), "Conditional panelists")
    parts = re.split(r"^### ", text, flags=re.MULTILINE)
    (part,) = [p for p in parts if p.startswith(f"{title}\n")]
    return collapsed(part)


def _security() -> str:
    return _subsection("security-engineer")


def _gherkin() -> str:
    return _subsection("gherkin-quality-critic")


def _security_surface_bullets() -> list[str]:
    block = h2_section(_panel(), "Conditional panelists").split("### gherkin")[0]
    return re.findall(r"^- (.+)$", block, flags=re.MULTILINE)


def test_security_engineer_runs_on_exactly_the_listed_security_surfaces() -> None:
    assert _security_surface_bullets() == list(SECURITY_SURFACES)


def test_security_engineer_is_added_when_any_input_touches_a_surface() -> None:
    assert re.search(
        r"Add `security-engineer` to the panel when any input touches one of "
        r"these security surfaces",
        _security(),
    )
    assert re.search(
        r"Decide from the source text, not from the argument alone", _security()
    )


def test_security_engineer_is_not_dispatched_and_skipped_without_a_surface() -> None:
    assert re.search(
        r"When no input touches a security surface, do not dispatch it\. "
        r"Write the reason `no security surface` to "
        r"`D/panel/security-engineer\.skip`",
        _security(),
    )


def test_a_blue_export_button_is_the_spec_with_no_security_surface() -> None:
    assert re.search(
        r'"The export button is blue" is a spec with no security surface', _security()
    )


def test_security_engineer_trigger_quote_goes_to_its_trigger_file() -> None:
    assert re.search(
        r"When it is dispatched, copy the passage that triggered it.* to "
        r"`D/panel/security-engineer\.trigger`",
        _security(),
    )


def test_security_engineer_prompt_comes_from_compose_prompt() -> None:
    assert re.search(r"Compose its prompt with `compose_prompt\.py`", _security())


def test_gherkin_is_detected_once_before_dispatch() -> None:
    assert re.search(r"Run `detect_gherkin\.py` once, before dispatch", _gherkin())
    assert 'detect_gherkin.py" --work-dir D' in _gherkin()


def test_two_gherkin_instances_are_dispatched_when_gherkin_is_detected() -> None:
    assert re.search(
        r"When it prints at least one id, dispatch exactly two instances of the "
        r"`gherkin-quality-critic` agent, named `gherkin-quality-critic-1` and "
        r"`gherkin-quality-critic-2`",
        _gherkin(),
    )


def test_gherkin_prompts_are_native_per_the_dispatch_knowledge_file() -> None:
    gherkin = _gherkin()

    assert "gherkin-quality-review-dispatch.md" in gherkin
    assert re.search(r"Compose each prompt with `--native`", gherkin)
    assert re.search(
        r"compose_prompt\.py\" --panelist gherkin-quality-critic-1 .*--native", gherkin
    )
    assert re.search(
        r"Compose the second prompt with `--panelist gherkin-quality-critic-2` "
        r"and `--native`",
        gherkin,
    )


def test_gherkin_critics_are_not_dispatched_and_skipped_without_gherkin() -> None:
    assert re.search(
        r"When it prints nothing, do not dispatch either instance\. "
        r"Write the reason `no Gherkin` to "
        r"`D/panel/gherkin-quality-critic-1\.skip` and to "
        r"`D/panel/gherkin-quality-critic-2\.skip`",
        _gherkin(),
    )


def test_every_script_the_panel_reference_runs_is_in_the_skill_bash_grant() -> None:
    grant = (
        SKILL.read_text(encoding="utf-8").split("allowed-tools:", 1)[1].splitlines()[0]
    )
    commands = [
        line.strip()
        for block in fenced_blocks(_panel(), "bash")
        for line in block.splitlines()
        if line.strip().startswith("python3 ")
    ]

    assert commands
    for command in commands:
        prefix = command.split(" --", 1)[0]
        assert f"{prefix} *" in grant, command


def test_dispatch_knowledge_file_names_refine_spec_as_a_caller() -> None:
    text = (PLUGIN_ROOT / "knowledge" / "gherkin-quality-review-dispatch.md").read_text(
        encoding="utf-8"
    )

    assert "`/refine-spec` also cites the Dispatch section" in text


@pytest.mark.parametrize(
    "agent_file", ["agents/gherkin-quality-critic.md", "agents/security-engineer.md"]
)
def test_registry_row_names_refine_spec_as_a_dispatcher(agent_file: str) -> None:
    registry = (PLUGIN_ROOT / "knowledge" / "agent-registry.md").read_text(
        encoding="utf-8"
    )
    row = next(line for line in registry.splitlines() if f"`{agent_file}`" in line)

    assert "`/refine-spec`" in row


def _panel_script_calls() -> list[tuple[str, str]]:
    """`(script path under the plugin root, flags text)` per quoted python3 call."""
    return [
        (script, rest)
        for block in fenced_blocks(_panel(), "bash")
        for line in block.splitlines()
        for script, rest in INVOCATION_RE.findall(line.strip())
    ]


@pytest.mark.parametrize(("script", "rest"), _panel_script_calls())
def test_every_flag_a_panel_command_names_is_listed_by_the_script(
    script: str, rest: str
) -> None:
    flags = re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", rest)
    listed = help_text(script)

    assert flags
    assert not [f for f in flags if not flag_listed_in_help(f, listed)]
