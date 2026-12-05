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
GHERKIN_AGENT = "gherkin-quality-critic"
GHERKIN_PANELIST_1_PATTERN, GHERKIN_PANELIST_2_PATTERN = (
    re.escape(n) for n in panel_roster.GHERKIN_PANELISTS
)
SECURITY_PANELIST_PATTERN = re.escape(panel_roster.SECURITY_PANELIST)
_ROW_RE = re.compile(r"^\| `([a-z0-9-]+)` \| (.+?) \|$", re.MULTILINE)


def _panel_text() -> str:
    return PANEL.read_text(encoding="utf-8")


def _section(name: str) -> str:
    return collapsed(h2_section(_panel_text(), name))


def _roster_rows() -> dict[str, str]:
    return dict(_ROW_RE.findall(h2_section(_panel_text(), "Roster")))


def test_roster_every_run_critics_match_the_required_panelists() -> None:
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
    match = re.search(
        r"^Panel: .*$", h2_section(_panel_text(), "Panel line"), re.MULTILINE
    )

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


def _subsection(name: str) -> str:
    """The `### <name>` part of the Conditional panelists section."""
    text = h2_section(_panel_text(), "Conditional panelists")
    parts = re.split(r"^### ", text, flags=re.MULTILINE)
    (part,) = [p for p in parts if p.startswith(f"{name}\n")]
    return collapsed(part)


def _security() -> str:
    return _subsection(panel_roster.SECURITY_PANELIST)


def _gherkin() -> str:
    return _subsection(GHERKIN_AGENT)


def _security_surface_bullets() -> list[str]:
    block = h2_section(_panel_text(), "Conditional panelists").split(
        f"### {GHERKIN_AGENT}"
    )[0]
    return re.findall(r"^- (.+)$", block, flags=re.MULTILINE)


def test_security_engineer_runs_on_exactly_the_listed_security_surfaces() -> None:
    assert _security_surface_bullets() == list(SECURITY_SURFACES)


def test_security_engineer_is_added_when_any_input_touches_a_surface() -> None:
    assert re.search(
        rf"Add `{SECURITY_PANELIST_PATTERN}` to the panel when any input touches one of "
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
        rf"`D/panel/{SECURITY_PANELIST_PATTERN}\.skip`",
        _security(),
    )


def test_a_blue_export_button_is_the_spec_with_no_security_surface() -> None:
    assert re.search(
        r'"The export button is blue" is a spec with no security surface', _security()
    )


def test_security_engineer_trigger_quote_goes_to_its_trigger_file() -> None:
    assert re.search(
        r"When it is dispatched, copy the passage that triggered it.* to "
        rf"`D/panel/{SECURITY_PANELIST_PATTERN}\.trigger`",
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
        rf"`{GHERKIN_AGENT}` agent, named `{GHERKIN_PANELIST_1_PATTERN}` and `{GHERKIN_PANELIST_2_PATTERN}`",
        _gherkin(),
    )


def test_gherkin_prompts_are_native_per_the_dispatch_knowledge_file() -> None:
    gherkin = _gherkin()

    assert "gherkin-quality-review-dispatch.md" in gherkin
    assert re.search(r"Compose each prompt with `--native`", gherkin)
    assert re.search(
        rf"compose_prompt\.py\" --panelist {GHERKIN_PANELIST_1_PATTERN} .*--native",
        gherkin,
    )
    assert re.search(
        rf"Compose the second prompt with `--panelist {GHERKIN_PANELIST_2_PATTERN}` and `--native`",
        gherkin,
    )


def test_gherkin_critics_are_not_dispatched_and_skipped_without_gherkin() -> None:
    assert re.search(
        r"When it prints nothing, do not dispatch either instance\. "
        r"Write the reason `no Gherkin` to "
        rf"`D/panel/{GHERKIN_PANELIST_1_PATTERN}\.skip` and to `D/panel/{GHERKIN_PANELIST_2_PATTERN}\.skip`",
        _gherkin(),
    )


def test_every_script_the_panel_reference_runs_is_in_the_skill_bash_grant() -> None:
    grant = (
        SKILL.read_text(encoding="utf-8").split("allowed-tools:", 1)[1].splitlines()[0]
    )
    commands = [
        line.strip()
        for block in fenced_blocks(_panel_text(), "bash")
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


REGISTRY_AGENTS = (
    *panel_roster.REQUIRED_PANELISTS,
    panel_roster.SECURITY_PANELIST,
    GHERKIN_AGENT,
)


@pytest.mark.parametrize("agent", REGISTRY_AGENTS)
def test_registry_row_lists_refine_spec_as_a_dispatcher(agent: str) -> None:
    registry = (PLUGIN_ROOT / "knowledge" / "agent-registry.md").read_text(
        encoding="utf-8"
    )
    row = next(line for line in registry.splitlines() if f"`agents/{agent}.md`" in line)

    # A sentence that starts "Dispatched by" lists `/refine-spec` as a dispatcher;
    # "never dispatched by" does not match.
    assert re.search(r"(?:^|\. )Dispatched by [^|]*`/refine-spec`", row), row


def _panel_script_calls() -> list[tuple[str, str]]:
    """`(script path under the plugin root, flags text)` per quoted python3 call."""
    return [
        (script, rest)
        for block in fenced_blocks(_panel_text(), "bash")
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


def test_conditional_decisions_and_detection_come_before_the_panel_line() -> None:
    conditional = _section("Conditional panelists")

    assert re.search(
        r"Make both decisions below, and run `detect_gherkin\.py`, before you "
        r"print the panel line",
        conditional,
    )
    assert re.search(
        r"On exit 2, print the one-line cause and the path of `D`\. "
        r"Stop before the panel line\. Dispatch nothing and write no report",
        conditional,
    )
