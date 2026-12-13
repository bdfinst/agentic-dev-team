"""Content test: /build dispatches at the tier `escalate_tier.py` prints.

Scans the /build skill files. Each listed site is either a pointer to
`knowledge/tier-dispatch-protocol.md` or marked exempt with a reason, no
Agent-call `model` parameter holds a tier name, and the step report names the
escalation.

speculative-build's exempt marker is owned by
`test_code_review_tier_override.py`, which lists it in its `DISPATCH_SITES`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from _tier_dispatch_scan import (
    EXEMPT_RE,
    MARKER_RE,
    PLACEHOLDER,
    POINTER_RE,
    foreign_model_values,
    normalized_unit,
    pointer_target,
    unit_holding,
)

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
SKILLS_DIR = PLUGIN_ROOT / "skills"
BUILD_DIR = SKILLS_DIR / "build"
BUILD_SKILL = BUILD_DIR / "SKILL.md"
PROTOCOL_PATH = PLUGIN_ROOT / "knowledge" / "tier-dispatch-protocol.md"
sys.path.insert(0, str(PLUGIN_ROOT / "scripts" / "lib"))

POINTER = "pointer"
EXEMPT = "exempt"

VERIFICATION_REDISPATCH_ANCHOR = "**Verification-mode re-dispatch (#1628)"

#: Every Agent dispatch on the /build path:
#: (file under skills/, text that identifies the site, how it is handled).
DISPATCH_SITES = [
    ("build/SKILL.md", "in **criteria verification mode**: pass it", EXEMPT),
    ("build/SKILL.md", "**Implementer tier dispatch.**", POINTER),
    ("build/SKILL.md", "- **complex**: **Dispatch-capability gate", POINTER),
    ("build/SKILL.md", "6. **Slice review checkpoint (batched).**", POINTER),
    ("build/SKILL.md", VERIFICATION_REDISPATCH_ANCHOR, EXEMPT),
    ("build/SKILL.md", "Dispatch `acceptance-examiner` by `subagent_type`", EXEMPT),
]
POINTER_SITES = [site for site in DISPATCH_SITES if site[2] == POINTER]
EXEMPT_SITES = [site for site in DISPATCH_SITES if site[2] == EXEMPT]
MIN_EXEMPT_REASON_WORDS = 3
REPORT_ANCHOR = "**Step report escalation line.**"
IMPLEMENTER_ANCHOR = "**Implementer tier dispatch.**"


def scan_id(path: Path) -> str:
    return path.relative_to(PLUGIN_ROOT).as_posix()


def model_scan_files() -> list[Path]:
    return sorted([*BUILD_DIR.rglob("*.md"), PROTOCOL_PATH])


def marker_scan_paths() -> list[Path]:
    """The model-scan files plus every file that lists a dispatch site."""
    listed = {SKILLS_DIR / relative_path for relative_path, _, _ in DISPATCH_SITES}
    return sorted({*model_scan_files(), *listed})


# contract-pin: path: a pointer site links the shared protocol file and is not exempt
@pytest.mark.parametrize(
    ("relative_path", "anchor", "kind"),
    POINTER_SITES,
    ids=[anchor for _, anchor, _ in POINTER_SITES],
)
def test_pointer_site_links_the_protocol_and_is_not_exempt(relative_path, anchor, kind):
    path = SKILLS_DIR / relative_path
    unit = unit_holding(path, anchor)
    assert pointer_target(unit, path) == PROTOCOL_PATH.resolve(), (
        f"{anchor!r}: no `Tier dispatch:` link to the protocol file"
    )
    assert not EXEMPT_RE.search(unit), f"{anchor!r}: pointer site is marked exempt"


# contract-pin: path: an exempt site states a reason and carries no pointer
@pytest.mark.parametrize(
    ("relative_path", "anchor", "kind"),
    EXEMPT_SITES,
    ids=[anchor for _, anchor, _ in EXEMPT_SITES],
)
def test_exempt_site_states_a_reason_and_has_no_pointer(relative_path, anchor, kind):
    unit = unit_holding(SKILLS_DIR / relative_path, anchor)
    exempt = EXEMPT_RE.search(unit)
    assert exempt, f"{anchor!r}: no `Tier dispatch exempt:` marker"
    reason = re.split(r"\.(?:\s|$)", exempt.group(1), maxsplit=1)[0]
    assert len(reason.split()) >= MIN_EXEMPT_REASON_WORDS, (
        f"{anchor!r}: exempt reason {reason!r} is under {MIN_EXEMPT_REASON_WORDS} words"
    )
    assert not POINTER_RE.search(unit), f"{anchor!r}: exempt site also has a pointer"


# contract-pin: path: a Tier dispatch marker in a file with no listed site is unlisted
@pytest.mark.parametrize("path", marker_scan_paths(), ids=scan_id)
def test_every_tier_dispatch_marker_is_an_enumerated_site(path):
    listed = [site for site in DISPATCH_SITES if SKILLS_DIR / site[0] == path]
    markers = MARKER_RE.findall(path.read_text(encoding="utf-8"))
    assert len(markers) == len(listed), (
        f"{scan_id(path)}: {len(markers)} markers, {len(listed)} listed sites"
    )


# contract-pin: path: no tier name sits in an Agent-call model parameter
@pytest.mark.parametrize("path", model_scan_files(), ids=scan_id)
def test_no_model_parameter_holds_a_non_placeholder_value(path):
    """Every `model` parameter in the scanned docs holds the printed-tier placeholder."""
    assert foreign_model_values(path.read_text(encoding="utf-8")) == []


# contract-pin: command: the implementer unit names --skill build and both --dispatch-kind values
def test_implementer_unit_names_skill_build_and_both_dispatch_kinds():
    unit = normalized_unit(BUILD_SKILL, IMPLEMENTER_ANCHOR)
    assert "`--skill build`" in unit
    assert "`--task-type <agent>:build`" in unit
    assert (
        "`--dispatch-kind build` for the implementer or `review` for a checkpoint lens"
        in unit
    )


# contract-pin: command: the Agent call passes model only when decide prints a different tier
def test_implementer_unit_passes_model_only_when_the_tier_differs():
    unit = normalized_unit(BUILD_SKILL, IMPLEMENTER_ANCHOR)
    assert (
        "Pass `model: <dispatch tier>` only when `decide` prints a tier that differs"
        in unit
    )


# contract-pin: anchor: the implementer unit carves out the verification-mode re-dispatch
def test_implementer_unit_carves_out_the_exempt_verification_redispatch():
    unit = normalized_unit(BUILD_SKILL, IMPLEMENTER_ANCHOR)
    assert "except the verification-mode re-dispatch" in unit
    redispatch = unit_holding(BUILD_SKILL, VERIFICATION_REDISPATCH_ANCHOR)
    assert EXEMPT_RE.search(redispatch), (
        "the carved-out re-dispatch is not marked exempt"
    )


# contract-pin: command: with the flag off decide still runs and writes a shadow row
def test_implementer_unit_states_the_flag_off_shadow_row():
    unit = normalized_unit(BUILD_SKILL, IMPLEMENTER_ANCHOR)
    assert (
        "With `DEV_TEAM_TIER_ESCALATION` off, `decide` still runs and writes a shadow row"
        in unit
    )


@pytest.mark.parametrize(
    ("literal_call", "expected"),
    [
        ("model: sonnet", "sonnet"),
        ("model: `opus`", "opus"),
        ('model="haiku"', "haiku"),
        ('"model": "opus"', "opus"),
    ],
)
def test_skill_copy_with_a_literal_model_fails_the_scan(literal_call, expected):
    text = BUILD_SKILL.read_text(encoding="utf-8")
    assert f"model: {PLACEHOLDER}" in text
    copy = text.replace(f"model: {PLACEHOLDER}", literal_call, 1)
    assert foreign_model_values(copy) == [expected]


# contract-pin: schema-field: the step report line names signals, start tier, and dispatch tier
def test_step_report_line_names_signals_start_tier_and_dispatch_tier():
    unit = normalized_unit(BUILD_SKILL, REPORT_ANCHOR)
    assert "`Escalation: <signals>; start <start>; dispatch <dispatch>`" in unit


# contract-pin: schema-field: the step report notes tier-decision-unavailable and the input size
@pytest.mark.parametrize(
    "note",
    [
        "For `decide` exit 2 the line is `Escalation: tier-decision-unavailable`.",
        (
            "For exit 3 the step is not dispatched, and the line is "
            "`Escalation: stopped; input size <N>`."
        ),
    ],
)
def test_step_report_line_covers_the_decide_error_exits(note):
    unit = normalized_unit(BUILD_SKILL, REPORT_ANCHOR)
    assert note in unit


# contract-pin: anchor: the report line sends the exit-code actions to the protocol section
def test_step_report_line_points_to_the_protocol_exit_codes():
    unit = unit_holding(BUILD_SKILL, REPORT_ANCHOR)
    assert 'The protocol\'s "Exit codes of `decide`"' in unit
    assert "## Exit codes of `decide`" in PROTOCOL_PATH.read_text(encoding="utf-8")


# contract-pin: command: the report line is omitted when decide exits 0 with dispatch equal to start
def test_step_report_line_is_omitted_when_dispatch_equals_start():
    unit = normalized_unit(BUILD_SKILL, REPORT_ANCHOR)
    assert (
        "When `decide` exits 0 with `dispatch` equal to `start` "
        "(always the case with `DEV_TEAM_TIER_ESCALATION` off), omit the line."
    ) in unit


COMMAND_BLOCK_RE = re.compile(r"```bash\n(.*?)```", re.DOTALL)
TASK_TYPE_RE = re.compile(r"--task-type\s+(\S+)")
PER_CALLER_ROW_RE = re.compile(r"^\|\s*`/(code-review|build)[^|]*\|(.*)$", re.MULTILINE)


def test_protocol_commands_are_parameterized_by_skill_and_share_one_task_type():
    text = PROTOCOL_PATH.read_text(encoding="utf-8")
    commands = "\n".join(COMMAND_BLOCK_RE.findall(text))
    assert "--skill <skill>" in commands
    assert "--skill code-review" not in commands
    assert set(TASK_TYPE_RE.findall(commands)) == {"<agent>:<skill>"}
    # decide, record-outcome, and next-attempt
    assert len(TASK_TYPE_RE.findall(commands)) == 3


def test_protocol_names_the_task_type_of_each_caller_in_a_mapping():
    text = PROTOCOL_PATH.read_text(encoding="utf-8")
    rows = PER_CALLER_ROW_RE.findall(text)
    callers = {caller for caller, _ in rows}
    assert callers == {"code-review", "build"}
    for caller, cells in rows:
        assert f"`<agent>:{caller}`" in cells


TIER_PER_ATTEMPT_ANCHOR = "- **Tier per attempt.**"
TEST_WRITING_ANCHOR = "- **Test-writing dispatch.**"
DEAD_END_ANCHOR = "- **Two identical consecutive signatures is a dead-end.**"
SIGNATURE_TABLE_ANCHOR = "- **Track signatures as in-context iteration state**"
ESCALATION_STOP_ANCHOR = (
    "- **The step-4 repair loop hits a failure-signature dead-end**"
)


def tier_per_attempt_unit() -> str:
    return normalized_unit(BUILD_SKILL, TIER_PER_ATTEMPT_ANCHOR)


# contract-pin: command: the repair loop calls start-run, record-outcome, next-attempt, then decide in that order
def test_repair_loop_calls_the_attempt_commands_in_order():
    unit = tier_per_attempt_unit()
    order = [
        "`start-run` once for the step",
        (
            "`record-outcome --run-id <run-id> --task-type <agent>:build"
            " --tier <dispatch tier of that attempt> --result pass|fail`"
        ),
        "`next-attempt --run-id <run-id> --task-type <agent>:build`",
        (
            "[`tier-dispatch-protocol.md`](../../knowledge/tier-dispatch-protocol.md)"
            " with `--failed-attempt-tier <dispatch tier of the failed attempt>`"
        ),
        "at the higher of `next-attempt`'s printed `tier` and the `dispatch` that `decide` prints",
    ]
    positions = [unit.find(part) for part in order]
    assert -1 not in positions, dict(zip(order, positions, strict=True))
    assert positions == sorted(positions)


# contract-pin: command: the loop hands off only on a handoff action, through the dead-end checkpoint
def test_repair_loop_hands_off_only_on_handoff_through_the_dead_end_checkpoint():
    unit = tier_per_attempt_unit()
    assert (
        "on `handoff`, stop and take the dead-end checkpoint and escalation below."
        in unit
    )
    dead_end = normalized_unit(BUILD_SKILL, DEAD_END_ANCHOR)
    assert "A `handoff` from `next-attempt`" in dead_end
    stop_rule = normalized_unit(BUILD_SKILL, ESCALATION_STOP_ANCHOR)
    assert "or `next-attempt` prints `handoff`" in stop_rule


# contract-pin: command: with the flag off next-attempt never hands off and the signature dead-end ends the loop
def test_repair_loop_with_the_flag_off_leaves_the_signature_dead_end_in_charge():
    unit = tier_per_attempt_unit()
    assert (
        "With `DEV_TEAM_TIER_ESCALATION` off, `next-attempt` prints the failed attempt's "
        "tier and never `handoff`, so only the signature dead-end ends the loop."
    ) in unit
    dead_end = normalized_unit(BUILD_SKILL, DEAD_END_ANCHOR)
    assert (
        "If iteration N+1's normalized signature equals iteration N's, stop" in dead_end
    )


# contract-pin: command: attempt 1's gate result is recorded at the initial dispatch's tier
def test_repair_loop_records_attempt_one_at_the_initial_dispatch_tier():
    unit = tier_per_attempt_unit()
    assert (
        "including attempt 1 (the first TEST-phase run of the initial dispatch, "
        "at that dispatch's tier), run `record-outcome"
    ) in unit, f"{TIER_PER_ATTEMPT_ANCHOR}: attempt 1 is not recorded"


# contract-pin: command: the retry dispatches at the higher of next-attempt's tier and decide's dispatch
def test_repair_loop_dispatches_at_the_higher_of_next_attempt_and_decide():
    unit = tier_per_attempt_unit()
    assert (
        "at the higher of `next-attempt`'s printed `tier` and the `dispatch` that "
        "`decide` prints (other signals, such as `tool-errors` or `stall`, can raise "
        "`decide` above `next-attempt`)"
    ) in unit, f"{TIER_PER_ATTEMPT_ANCHOR}: no higher-of rule"
    assert "`next-attempt` alone decides `handoff`" in unit, (
        f"{TIER_PER_ATTEMPT_ANCHOR}: handoff authority is not stated"
    )


# contract-pin: command: after a next-attempt exit 2 the failed attempt's tier is passed as --failed-attempt-tier
def test_repair_loop_passes_the_failed_tier_on_next_attempt_exit_two():
    unit = tier_per_attempt_unit()
    assert (
        "retry at the failed attempt's tier and pass that tier as "
        "`--failed-attempt-tier`"
    ) in unit, f"{TIER_PER_ATTEMPT_ANCHOR}: exit 2 gives no --failed-attempt-tier rule"


# contract-pin: command: the test-writing dispatch runs the build skill values and shares the step's run
def test_test_writing_dispatch_names_build_values_and_shares_the_run():
    unit = normalized_unit(BUILD_SKILL, TEST_WRITING_ANCHOR)
    assert "`--skill build`, `--dispatch-kind build`," in unit, (
        f"{TEST_WRITING_ANCHOR}: --skill/--dispatch-kind not named"
    )
    assert "It shares the step's run" in unit, f"{TEST_WRITING_ANCHOR}: run not shared"
    assert "both filter by task type" in unit, (
        f"{TEST_WRITING_ANCHOR}: the reason the run can be shared is missing"
    )
    assert "its own `start-run`" not in unit


# contract-pin: command: the retry's collect names the failed attempt's dispatch key
def test_repair_loop_passes_the_failed_attempts_recorder_key():
    unit = tier_per_attempt_unit()
    assert "`--recorder-key <dispatch_key of the failed attempt>`" in unit


def test_tier_handling_is_folded_into_the_one_failure_signature_loop():
    text = BUILD_SKILL.read_text(encoding="utf-8")
    assert text.count("**2a. Repair loop on failure") == 1
    assert text.count("iteration → signature") == 1
    table = normalized_unit(BUILD_SKILL, SIGNATURE_TABLE_ANCHOR)
    assert "(iteration → signature, dispatch tier)" in table
    assert text.count("next-attempt --run-id") == 1
    assert text.count("record-outcome --run-id") == 1


def test_repair_loop_adds_no_second_copy_of_the_protocol():
    unit = tier_per_attempt_unit()
    assert "decide --run-id" not in unit
    assert "collect --out" not in unit


# contract-pin: command: the test-writing dispatch uses the test-writing task type and names the mutation evidence files
def test_test_writing_dispatch_names_its_task_type_and_mutation_evidence():
    unit = normalized_unit(BUILD_SKILL, TEST_WRITING_ANCHOR)
    assert (
        "`--task-type <agent>:test-writing` in both `decide` and `record-outcome`"
        in unit
    )
    assert "`--copy mutation.json=<report>`" in unit
    assert "`--copy mutation-gate.json=<gate output>`" in unit


def test_test_writing_names_match_what_the_weak_tests_signal_reads():
    from tier_signals import attempt_signals

    unit = unit_holding(BUILD_SKILL, TEST_WRITING_ANCHOR)
    task_suffix = re.search(r"--task-type <agent>:([\w-]+)", unit)
    copy_names = re.findall(r"--copy ([\w.-]+)=", unit)
    assert (
        task_suffix and task_suffix.group(1) == attempt_signals.TEST_WRITING_TASK_TYPE
    )
    assert sorted(copy_names) == sorted(
        [attempt_signals.MUTATION_REPORT_FILE, attempt_signals.MUTATION_GATE_FILE]
    )
