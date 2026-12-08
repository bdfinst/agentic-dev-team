"""Doc-shape contract for /coverage-delta's scoped mutation step (Slice 2 of
plans/mutation-testing-every-phase.md, issue #285).

The worker measures and reports; it never halts on net-new survivors.
These tests guard the doc-only invariants: the gating flags, the four
status values, the policy-free assertion, and atomic-write semantics for
mutation-history.json.

Note on the concurrent-write Gherkin scenario: it is asserted at the
documentation level only (SKILL.md prescribes temp-file-then-rename and
forbids direct overwrite). Behavioral atomicity is verified by code
review, not by this RED gate. See Slice 2 RED notes in the plan.

Ported from tests/skills/coverage_delta_mutation_tests.bats (issue #674).
"""

from __future__ import annotations

import re

from skill_doc_helpers import (
    PLUGIN_ROOT,
    frontmatter_fields,
    grep,
    option_flags,
    parse_arguments_section,
    section,
)

SKILL = PLUGIN_ROOT / "skills" / "coverage-delta" / "SKILL.md"


def _text() -> str:
    return SKILL.read_text()


def _step_2b() -> str:
    # Extract the Step 2b body — from the `### 2b.` heading up to the next
    # `### N.` step heading or the next `##` section. Mirrors the step2()
    # helper pattern in test_quality_targets_converge_mutation_reuse.py.
    return section(
        _text(),
        r"^### 2b\.",
        boundary_pattern=r"^### \d+\b|^## ",
        include_start_line=False,
    )


def _parse_arguments_section() -> str:
    return parse_arguments_section(_text())


# --- Flag surface -----------------------------------------------------------


def test_skill_argument_hint_and_parse_arguments_list_the_same_flags_including_story_files():
    hinted = option_flags(frontmatter_fields(_text())["argument-hint"])
    assert "--story-files" in hinted
    assert hinted == option_flags(_parse_arguments_section())


def test_skill_parse_arguments_names_story_pre_existing():
    assert grep(r"--story", _parse_arguments_section())


# --- Step 2b gating: both --story AND --story-files must be present --------


def test_skill_has_a_step_2b_measure_scoped_mutation_heading():
    # The literal "Step 2b" appears in body prose as well; tighten to the
    # actual heading line so we regress when someone removes the section
    # but leaves a dangling reference.
    assert grep(r"^### 2b\.", _text())


def test_skill_step_2b_body_names_both_story_and_story_files_as_gating_conditions():
    body = _step_2b()
    assert "--story-files" in body
    assert grep(r"--story\b", body)


def test_skill_step_2b_passes_mutation_testing_only_flags_it_lists_and_is_a_registered_caller():
    invocation = re.search(r"`/mutation-testing ([^`]*)`", _step_2b())
    assert invocation, "Step 2b invokes no /mutation-testing command"
    mutation_testing = PLUGIN_ROOT / "skills" / "mutation-testing"
    listed = option_flags(
        parse_arguments_section((mutation_testing / "SKILL.md").read_text())
    )
    passed = option_flags(re.sub(r"<[^>]*>", "", invocation.group(1)))
    assert "--workflow-managed-approval" in passed
    assert passed <= listed
    registry = (mutation_testing / "references" / "workflow-callers.md").read_text()
    assert "coverage-delta" in re.findall(r"\[`/([a-z-]+)`\]", registry)


# --- Worker policy: measurement only, never halts ---------------------------


def test_skill_explicit_statement_worker_measures_does_not_halt_on_net_new_survivors():
    # The plan pins this literal sentence (or substring-equivalent) as the
    # worker/policy boundary. Drift here means a reviewer can't tell
    # whether the worker or orchestrator owns the gate.
    assert grep(r"measures.+reports.+(NOT|does not).+halt", _text())


def test_skill_documents_exit_code_0_on_net_new_survivors_non_zero_only_on_tool_failure():
    assert grep(
        r"exit (code )?0.*net.new|net.new.*exit (code )?0|non-zero.*tool (execution )?failure",
        _text(),
        ignore_case=True,
    )


# --- Status enum -----------------------------------------------------------


def test_skill_documents_status_enum_ok_net_new_survivors_first_measurement_tool_unavailable():
    text = _text()
    for val in ("ok", "net_new_survivors", "first_measurement", "tool_unavailable"):
        assert grep(rf'"?{val}"?', text), f"missing status value: {val}"


def test_skill_status_enum_matches_the_mutation_gate_reference_and_adds_skipped_empty_scope():
    def statuses(text: str) -> set[str]:
        match = re.search(r'"status":\s*"([^"]+)"', text)
        assert match, "no status enum in the result block"
        return {value.strip() for value in match.group(1).split("|")}

    reference = (
        PLUGIN_ROOT / "skills" / "coverage-delta" / "references" / "mutation-gate.md"
    ).read_text()
    assert statuses(_text()) == statuses(reference)
    assert "skipped_empty_scope" in statuses(_text())


# --- Baseline-of-record rule -----------------------------------------------


def test_skill_documents_most_recent_mutation_history_entry_per_file_is_the_baseline_of_record():
    assert grep(
        r"most recent.+(history|entry).+(file|baseline)|baseline.of.record",
        _text(),
        ignore_case=True,
    )


def test_skill_documents_first_measurement_survivors_before_null_delta_null():
    assert grep(
        r"first.measurement|survivors_before.+null|first measurement",
        _text(),
        ignore_case=True,
    )


# --- Equivalent-mutant filter ----------------------------------------------


def test_skill_documents_filtering_status_equivalent_before_computing_delta():
    assert grep(
        r"filter.+equivalent|equivalent.+(filter|exclude)|exclude.+equivalent",
        _text(),
        ignore_case=True,
    )


def test_skill_documents_filtering_status_accepted_before_computing_delta():
    # Issue #1369: a documented, rationale-bearing "accepted" deferral must
    # never read as a regression — filtered the same way "equivalent" is.
    assert grep(
        r"filter.+accepted|accepted.+(filter|exclude)|exclude.+accepted",
        _text(),
        ignore_case=True,
    )


# --- Atomic-write semantics for mutation-history.json ----------------------


# contract-pin: path: mutation-history.json, the history file scripts/mutation_yield_steering.py --history reads
def test_skill_documents_mutation_history_json_as_the_per_file_history_file():
    assert "mutation-history.json" in _text()


def test_skill_documents_temp_file_then_rename_idiom_for_mutation_history_json():
    # Concurrent-write Gherkin scenario asserted at doc level only.
    assert grep(
        r"temp(-| )file.+rename|rename.+temp(-| )file|atomic.+(write|rename)",
        _text(),
        ignore_case=True,
    )


# --- Tool-unavailable degradation surfaces /setup --------------------------


# contract-pin: schema-field: prior_tool key of the tool_unavailable result block that /test-improve phase docs (coverage-delta/references/mutation-gate.md) consume
def test_skill_documents_tool_disappears_mid_run_scenario_records_prior_tool():
    assert "prior_tool" in _text()


def test_skill_tool_unavailable_bullet_names_only_skills_that_exist_including_setup():
    bullet = next(
        line for line in _step_2b().splitlines() if "`tool_unavailable`" in line
    )
    commands = set(re.findall(r"`/([a-z][a-z-]*)`", bullet))
    assert "setup" in commands
    for name in commands:
        assert (PLUGIN_ROOT / "skills" / name / "SKILL.md").is_file(), name


# --- Result block schema on stdout -----------------------------------------


def test_skill_documents_json_result_block_with_status_mutation_story_story_files():
    text = _text()
    for key in ("status", "mutation", "story", "story_files"):
        assert grep(rf'"?{key}"?', text), f"missing result-block key: {key}"


# --- Convergence-loop reuse: --story alone (no --story-files) is a no-op ---


def test_skill_story_without_story_files_triggers_no_mutation_run_convergence_loop_callable():
    # The Slice 2 contract: without --story-files, no scoped mutation, no
    # mutation-history.json write. This preserves the existing
    # /quality-targets-converge call path.
    assert grep(
        r"(without|no).+--story-files.+(no|skip).+(mutation|history)|--story alone",
        _text(),
        ignore_case=True,
    )


# --- --story-files glob matches zero files ----------------------------------


def test_skill_documents_skipped_empty_scope_for_empty_story_files_glob():
    assert grep(
        r"empty.+(--story-files|scope)|skipped_empty_scope", _text(), ignore_case=True
    )


def test_skill_documents_history_entry_write_on_empty_story_files_scope():
    # Gherkin 'Then' for the empty-scope scenario: mutation-history GETS an
    # entry with status:'skipped_empty_scope'. The doc must say so or
    # operators can't tell whether the worker silently dropped the Story.
    assert grep(r"one history entry|history entry recorded", _text(), ignore_case=True)


# --- Markdown row template gains a Mutants column --------------------------


def test_skill_parent_issue_markdown_row_template_includes_a_mutants_column():
    assert grep(r"[Mm]utants.*Δ|Δ.*[Mm]utants|Mutants <count>", _text())
