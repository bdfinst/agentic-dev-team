"""Text guards for the /refine-spec panel reference.

These tests read authored prose in `references/panel.md`. They show that a
dispatch rule is documented and cannot show that the model follows it at run
time. A required critic the model leaves out is caught at report time instead:
the roster lists it as `not run`.
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    Invocation,
    assert_flags_listed,
    collapsed,
    documented_invocations,
    fenced_blocks,
    h2_section,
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


def test_roster_not_run_status_is_the_one_the_script_gives_a_required_critic_with_no_result() -> (
    None
):
    documented = re.search(
        r"required critic that has no result as `([^`]+)`", _section("Roster")
    )
    assert documented
    required = [
        entry
        for entry in panel_roster.coverage({}, {})
        if entry.panelist in panel_roster.REQUIRED_PANELISTS
    ]
    assert required
    assert {entry.status for entry in required} == {documented.group(1)}


def test_roster_dispatch_count_word_is_the_number_of_required_critics() -> None:
    words = {"two": 2, "three": 3, "four": 4, "five": 5}
    documented = re.search(
        r"Dispatch all (\w+) on every run that passes intake", _section("Roster")
    )
    assert documented
    assert words[documented.group(1)] == len(panel_roster.REQUIRED_PANELISTS)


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


def test_dispatch_knowledge_file_names_refine_spec_files_that_exist() -> None:
    text = collapsed(
        (PLUGIN_ROOT / "knowledge" / "gherkin-quality-review-dispatch.md").read_text(
            encoding="utf-8"
        )
    )
    paragraph = re.search(r"`/refine-spec` also cites .*?(?= `/|\Z)", text)
    assert paragraph
    paths = re.findall(r"`(skills/refine-spec/[\w/.-]+)`", paragraph.group(0))
    assert "skills/refine-spec/references/panel.md" in paths
    for path in paths:
        assert (PLUGIN_ROOT / path).is_file(), path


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


def _panel_script_calls() -> list[Invocation]:
    """The quoted python3 calls in the panel doc's bash blocks."""
    return documented_invocations(
        line
        for block in fenced_blocks(_panel_text(), "bash")
        for line in block.splitlines()
    )


def _call_id(call: Invocation) -> str:
    return f"{call.script.rsplit('/', 1)[-1]}-{call.subcommand or 'nosub'}"


def test_the_panel_doc_names_at_least_one_script_command() -> None:
    assert _panel_script_calls()


@pytest.mark.parametrize("call", _panel_script_calls(), ids=_call_id)
def test_every_flag_a_panel_command_names_is_listed_by_the_script(
    call: Invocation,
) -> None:
    assert call.flags
    assert_flags_listed(*call)


def test_documented_exit_code_for_a_bad_work_dir_is_the_one_detect_gherkin_returns(
    tmp_path,
) -> None:
    documented = re.search(r"On exit (\d)", _section("Conditional panelists"))
    assert documented
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "detect_gherkin.py"),
            "--work-dir",
            str(tmp_path / "missing"),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == int(documented.group(1))
