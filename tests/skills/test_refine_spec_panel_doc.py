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
from skill_doc_helpers import PLUGIN_ROOT, collapsed, h2_section

SCRIPTS = PLUGIN_ROOT / "skills" / "refine-spec" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import panel_roster  # type: ignore[import-not-found]

PANEL = PLUGIN_ROOT / "skills" / "refine-spec" / "references" / "panel.md"
EVERY_RUN = "Every run that passes intake"
_ROW_RE = re.compile(r"^\| `([a-z0-9-]+)` \| (.+?) \|$", re.MULTILINE)


def _panel() -> str:
    return PANEL.read_text(encoding="utf-8")


def _section(name: str) -> str:
    return collapsed(h2_section(_panel(), name))


def _roster_rows() -> dict[str, str]:
    return dict(_ROW_RE.findall(h2_section(_panel(), "Roster")))


def test_roster_dispatches_every_required_critic_on_every_run() -> None:
    rows = _roster_rows()

    for critic in panel_roster.REQUIRED_PANELISTS:
        assert rows.get(critic) == EVERY_RUN, critic


def test_roster_table_names_no_required_critic_the_script_lacks() -> None:
    rows = _roster_rows()
    every_run = {name for name, runs in rows.items() if runs == EVERY_RUN}

    assert every_run == set(panel_roster.REQUIRED_PANELISTS)


def test_roster_says_a_required_critic_with_no_result_is_listed_not_run() -> None:
    assert re.search(
        r"required critic that has no result as `not run`", _section("Roster")
    )


def test_roster_says_the_ux_skip_comes_from_the_critic_not_the_dispatch() -> None:
    roster = _section("Roster")

    assert "plan-review-ux" in roster
    assert re.search(r"skip envelope when the spec has no user-facing surface", roster)
    assert re.search(r"not a reason to leave it out of the dispatch", roster)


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


def _security() -> str:
    return _section("Conditional panelists")


@pytest.mark.parametrize("surface", SECURITY_SURFACES)
def test_security_engineer_runs_on_each_listed_security_surface(surface: str) -> None:
    assert f"- {surface}" in h2_section(_panel(), "Conditional panelists")


def test_security_engineer_is_skipped_with_the_no_security_surface_reason() -> None:
    assert re.search(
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
        r"copy the passage that triggered it.* to "
        r"`D/panel/security-engineer\.trigger`",
        _security(),
    )


def test_security_engineer_prompt_comes_from_compose_prompt() -> None:
    assert re.search(r"Compose its prompt with `compose_prompt\.py`", _security())
