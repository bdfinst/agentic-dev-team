"""Sliced-mode's per-slice panel dispatch names the same dispatch-batching
scripts the legacy `/code-review` path uses. Each script, flag and event the
document names is checked against the real program (`--help`), and the
`SKILL.md` step it cross-references must exist.
"""

from __future__ import annotations

import re
import subprocess
import sys

from skill_doc_helpers import PLUGIN_ROOT, section

SLICED_MODE = (PLUGIN_ROOT / "skills" / "code-review" / "sliced-mode.md").read_text(
    encoding="utf-8"
)
CODE_REVIEW_SKILL = (PLUGIN_ROOT / "skills" / "code-review" / "SKILL.md").read_text(
    encoding="utf-8"
)

_PANEL = section(SLICED_MODE, r"^## Per-slice review panel", boundary_pattern=r"^## ")
_PERSIST_AND_DROP = section(
    SLICED_MODE,
    r"^## Persist-and-drop and the progress ledger",
    boundary_pattern=r"^## ",
)

# A shell line in the document that runs a shipped script: the path under the
# plugin root, then the rest of the line (flags and values).
_SCRIPT_CALL_RE = re.compile(r'"\$\{?CLAUDE_PLUGIN_ROOT\}?/([\w/.-]+\.py)"([^\n]*)')


def _documented_call(text: str, script_name: str) -> tuple[str, str]:
    """(plugin-relative script path, rest of the line) of the documented call."""
    calls = [m.groups() for m in _SCRIPT_CALL_RE.finditer(text)]
    matching = [c for c in calls if c[0].endswith(f"/{script_name}")]
    assert matching, f"no documented call to {script_name}"
    return matching[0]


def _help(script_rel: str, *subcommand: str) -> str:
    script = PLUGIN_ROOT / script_rel
    assert script.is_file(), f"{script_rel} does not exist in the plugin"
    result = subprocess.run(
        [sys.executable, str(script), *subcommand, "--help"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _flags(rest: str) -> list[str]:
    flags = re.findall(r"(?<!\S)(--[a-z][a-z-]*)", rest)
    assert flags
    return flags


def test_panel_dispatch_calls_dispatch_waves_with_flags_the_script_accepts():
    script, rest = _documented_call(_PANEL, "dispatch_waves.py")
    helptext = _help(script)
    assert [f for f in _flags(rest) if f not in helptext] == []


def test_persist_and_drop_calls_dispatch_reconcile_with_flags_the_script_accepts():
    script, rest = _documented_call(_PERSIST_AND_DROP, "dispatch_reconcile.py")
    flags = _flags(rest)
    assert {"--dispatched", "--returned"} <= set(flags)
    helptext = _help(script)
    assert [f for f in flags if f not in helptext] == []


def test_persist_and_drop_passes_a_flag_the_ledger_write_section_cli_accepts():
    named = re.search(
        r"`ledger\.py (write-section)`.*?Pass `(--[a-z-]+)`",
        _PERSIST_AND_DROP,
        re.DOTALL,
    )
    assert named, "write-section call and its flag not found"
    subcommand, flag = named.groups()
    assert flag in _help("skills/code-review/scripts/ledger.py", subcommand)


def test_persist_and_drop_emits_a_boundary_event_the_cli_accepts():
    script, rest = _documented_call(_PERSIST_AND_DROP, "boundary_events.py")
    helptext = _help(script)
    event = re.search(r"--event (\S+)", rest)
    assert event
    assert [f for f in _flags(rest) if f not in helptext] == []
    assert event.group(1) in helptext


def test_persist_and_drop_cross_references_only_existing_code_review_skill_steps():
    steps = re.findall(r"`SKILL\.md` Step (\d+)", _PERSIST_AND_DROP)
    assert steps, "no SKILL.md step cross-reference"
    headings = set(re.findall(r"^### (\d+)\. ", CODE_REVIEW_SKILL, re.MULTILINE))
    assert [n for n in steps if n not in headings] == []
