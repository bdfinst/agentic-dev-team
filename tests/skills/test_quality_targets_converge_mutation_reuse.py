"""Doc-shape contract for /quality-targets-converge mutation-history.json
reuse (Slice 4 of plans/mutation-testing-every-phase.md, issue #287).

Step 2 gains a "Mutation — reuse rule" sub-step that runs BEFORE the
existing /mutation-testing invocation. Files with a non-stale, non-tool-
unavailable history entry are reused; absent / stale / tool_unavailable
entries are measured fresh and written back as synthetic entries.

Step 4 (priority order) and Step 5 (loop body) are out of scope. The
snapshot fixture pins their byte content — drift there is a contract
violation. No git merge-base at test time (anti-flake for shallow clones).

Ported from tests/skills/quality_targets_converge_mutation_reuse_tests.bats
(issue #674).
"""

from __future__ import annotations

import re

from skill_doc_helpers import (
    PLUGIN_ROOT,
    REPO_ROOT,
    flag_listed_in_help,
    grep,
    help_text,
    section,
)

SKILL = PLUGIN_ROOT / "skills" / "quality-targets-converge" / "SKILL.md"
SCRIPTS = PLUGIN_ROOT / "scripts"
SNAPSHOT = (
    REPO_ROOT / "tests" / "fixtures" / "quality-targets-converge-steps-4-5.snapshot.md"
)


def _text() -> str:
    return SKILL.read_text()


def _step2() -> str:
    return section(_text(), r"^### 2\.", boundary_pattern=r"^### 3\.")


def _step6b() -> str:
    return section(_text(), r"^### 6b\.")


# Tracked storage, no opt-in gate: coverage and mutation history live under
# the workflow's tracked data/ directory, where the steering scripts read them.


def test_step_2_coverage_history_path_matches_the_coverage_steering_documented_usage():
    tracked = ".dev-team-reports/<workflow>/<slug>/data/coverage-history.json"
    steering = (SCRIPTS / "coverage_delta_steering.py").read_text()
    assert tracked in _step2()
    assert "/data/coverage-history.json" in steering
    assert flag_listed_in_help(
        "--history", help_text("scripts/coverage_delta_steering.py")
    )


def test_step_2_mutation_history_path_matches_the_mutation_steering_documented_usage():
    tracked = ".dev-team-reports/<workflow>/<slug>/data/mutation-history.json"
    steering = (SCRIPTS / "mutation_yield_steering.py").read_text()
    assert tracked in _step2()
    assert "/data/mutation-history.json" in steering
    assert flag_listed_in_help(
        "--history", help_text("scripts/mutation_yield_steering.py")
    )


# --- Reuse rule placement: BEFORE existing /mutation-testing call ----------


def test_step_2_mutation_reuse_rule_heading_or_label_appears():
    assert grep(r"reuse rule|mutation.+reuse", _step2(), ignore_case=True)


def test_step_2_reuse_rule_appears_before_the_fresh_mutation_testing_invocation():
    # Line-order check: the reuse-rule bullet must come before the bullet
    # that actually invokes /mutation-testing for fresh measurement. We
    # anchor the "fresh" line on "Invoke `/mutation-testing" (with the
    # backtick) to avoid matching incidental prose references.
    lines = _step2().splitlines()
    reuse_idx = next(
        (
            i
            for i, ln in enumerate(lines)
            if grep(r"reuse rule|mutation.+reuse", ln, ignore_case=True)
        ),
        None,
    )
    mut_idx = next(
        (i for i, ln in enumerate(lines) if "Invoke `/mutation-testing" in ln), None
    )
    assert reuse_idx is not None
    assert mut_idx is not None
    assert reuse_idx < mut_idx


# --- Reuse rule body: mtime check + tool_unavailable exclusion ------------


def test_step_2_reuse_rule_names_git_log_format_for_the_mtime_check():
    assert grep(r"git log.+%cI|format=%cI", _step2())


# contract-pin: schema-field: tool_unavailable status of a mutation-history.json entry, which the reuse rule skips
def test_step_2_reuse_rule_excludes_tool_unavailable_history_entries():
    assert "tool_unavailable" in _step2()


def test_step_2_documents_synthetic_phase_5_write_back_for_freshly_measured_files():
    assert grep(
        r"converge-<iteration>|synthetic.+(entry|writeback|write-back)|write.?back",
        _step2(),
        ignore_case=True,
    )


# --- Step 3.2: mutation reuse rule reads/writes the tracked data/ path,
# atomically.


def test_step_2_reuse_rule_write_back_documents_temp_file_then_rename():
    assert grep(r"temp-file-then-rename", _step2(), ignore_case=True)


# --- Step 3.3: whole-repo splice paragraph drops the knob-7 opt-in framing
# and always names the tracked path as available with no fallback.


def test_step_2_whole_repo_splice_names_no_knob_7_opt_in_or_declined():
    step2 = _step2()
    assert "knob-7" not in step2
    assert not grep(r"opt-in|opt in", step2, ignore_case=True)
    assert "declined" not in step2.lower()


def test_step_2_whole_repo_splice_names_tracked_data_path_as_always_available():
    step2 = _step2()
    assert ".dev-team-reports/<workflow>/<slug>/data/" in step2
    assert grep(r"always available", step2, ignore_case=True)


# --- converge-<n>.json schema additions ----------------------------------


# contract-pin: schema-field: reused_from_history key of the converge-<n>.json iteration file the /quality-targets-converge loop writes in the user's project
def test_step_2_converge_iteration_json_example_names_reused_from_history():
    assert "reused_from_history" in _step2()


# contract-pin: schema-field: measured_fresh key of the converge-<n>.json iteration file the /quality-targets-converge loop writes in the user's project
def test_step_2_converge_iteration_json_example_names_measured_fresh():
    assert "measured_fresh" in _step2()


# contract-pin: schema-field: total_files key of the converge-<n>.json iteration file the /quality-targets-converge loop writes in the user's project
def test_step_2_converge_iteration_json_example_names_total_files():
    assert "total_files" in _step2()


# --- Backward-compat fallback --------------------------------------------


def test_step_2_documents_fallback_when_mutation_history_json_is_absent():
    # Without this, an old orchestrator run from before the contract is
    # silently broken. Demand a labeled paragraph.
    assert grep(
        r"(backward.?compat|fallback).+absent|absent.+(fallback|backward)|"
        r"absent.+fall through|fall through.+absent",
        _step2(),
        ignore_case=True,
    )


# --- Operator visibility -------------------------------------------------


def test_step_2_or_6_operator_report_names_mutation_reused_n_measured_m_cost_saving_signal():
    # The reuse rule's only operator-visible justification is the
    # reused-vs-measured count. The Phase-5 converge report must surface it.
    assert grep(r"reused.+measured|mutation: reused", _text(), ignore_case=True)


# --- Issue #1369: "accepted" survivors filtered the same way "equivalent"
# ones already are, so a documented deferral never reads as a regression.


def test_step_2_filters_status_accepted_alongside_status_equivalent():
    assert grep(r'"equivalent".+"accepted"|"accepted".+"equivalent"', _step2())


# --- Step 3.4: Step 6b's gherkin-effectiveness rollup reads baselines from
# the tracked data/ path; --gherkin-md / --bindings-json stay in .claude/memory/.


def _rollup_flag_values(step6b: str, flags: tuple[str, ...]) -> dict[str, str]:
    options = "|".join(re.escape(flag) for flag in flags)
    return dict(re.findall(rf"({options}) (\S+)", step6b))


def test_step_6b_baseline_flags_are_rollup_options_reading_the_tracked_data_path():
    flags = ("--baseline-coverage", "--baseline-mutation")
    values = _rollup_flag_values(_step6b(), flags)
    rollup = (SCRIPTS / "gherkin_effectiveness_rollup.py").read_text()
    assert set(values) == set(flags)
    for flag, path in values.items():
        assert f'"{flag}"' in rollup
        assert path.startswith(".dev-team-reports/<workflow>/<slug>/data/")


def test_step_6b_gherkin_md_and_bindings_flags_are_rollup_options_reading_claude_memory():
    flags = ("--gherkin-md", "--bindings-json")
    values = _rollup_flag_values(_step6b(), flags)
    rollup = (SCRIPTS / "gherkin_effectiveness_rollup.py").read_text()
    assert set(values) == set(flags)
    for flag, path in values.items():
        assert f'"{flag}"' in rollup
        assert path.startswith(".claude/memory/<workflow>/<slug>/")


# --- Step 4 and Step 5 byte-identical to snapshot ------------------------


def test_step_4_step_5_step_text_byte_identical_to_snapshot_fixture():
    # Bash command substitution ($(...)) strips ALL trailing newlines from
    # both the extracted section and `cat`'d snapshot before the bats `=`
    # comparison — mirror that here rather than comparing raw file bytes.
    current = section(_text(), r"^### 4\.", boundary_pattern=r"^### 6\.")
    expected = SNAPSHOT.read_text()
    assert current.rstrip("\n") == expected.rstrip("\n")
