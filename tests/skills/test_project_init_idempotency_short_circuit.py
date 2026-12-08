"""#1778 — `/project-init` must short-circuit re-invocation on an
already-initialized project instead of re-running the full Steps 1-6
sequence every time.

Evidence (session-review, #1778): 119 invocations against a mid-range token
cost — a signature of repeated re-invocation rather than one heavy call.
"""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT, collapsed

PROJECT_INIT = (PLUGIN_ROOT / "skills" / "project-init" / "SKILL.md").read_text(
    encoding="utf-8"
)


def _step_0():
    body = collapsed(PROJECT_INIT)
    section = re.search(
        r"Step 0: Idempotency short-circuit.*?(?=### Step 1|\Z)", body, flags=re.DOTALL
    )
    assert section, "expected a Step 0 idempotency section before Step 1"
    return section.group(0)


def _step_6():
    body = collapsed(PROJECT_INIT)
    section = re.search(
        r"Step 6: Summary.*?(?=## Greenfield|\Z)", body, flags=re.DOTALL
    )
    assert section, "expected a Step 6: Summary section"
    return section.group(0)


# contract-pin: path: .claude/init-state.json whose last_run field Step 0 reads
def test_step_0_reads_last_run_state_from_init_state_json():
    section = _step_0()
    assert "init-state.json" in section
    assert "last_run" in section


# contract-pin: schema-field: all_slots_bound and capability_tools_resolved in the user's .claude/init-state.json record, kept for audit and telemetry readers
def test_step_6_writes_the_slot_and_capability_tool_resolution_fields():
    step_6 = _step_6()
    assert "all_slots_bound" in step_6
    assert "capability_tools_resolved" in step_6


# contract-pin: command: --force flag of /project-init that bypasses the Step 0 short-circuit
def test_force_flag_bypasses_the_short_circuit():
    body = collapsed(PROJECT_INIT)
    assert "--force" in body
    section = _step_0()
    assert "--force" in section


# contract-pin: path: .claude/init-state.json and its last_run field, which Step 6 writes and Step 0 reads back to compare last_run.stack on the next run
def test_step_6_actually_writes_the_last_run_snapshot():
    step_6 = _step_6()
    assert "last_run" in step_6
    assert "init-state.json" in step_6


# contract-pin: command: mcp.json and graphify checks that the Step 0 short-circuit still runs
def test_short_circuit_still_runs_the_two_standing_checks():
    section = _step_0()
    assert "mcp.json" in section.lower()
    assert "graphify" in section.lower()
