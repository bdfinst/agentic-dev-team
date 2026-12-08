"""Doc-shape contract for issue #521 additions to the /mutation-testing
skill: honest score, claimed score, timeout warning, NoCoverage-first
triage, mutation-type-aware guidance, and probe-file selection.

Plan: plans/mutation-testing-honest-score-and-triage.md — Slice 1
(SKILL.md) and Slice 2 (csharp-stryker-net.md).

Section guards against the SKILL.md / language-reference prose. The prose
is the deliverable; these guards regress when the contract drifts.

Ported from tests/skills/mutation_testing_skill_doc_tests.bats (issue #674).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    grep,
    section,
    section_outside_code,
)

MUTATION_TESTING = PLUGIN_ROOT / "skills" / "mutation-testing"
SKILL = MUTATION_TESTING / "SKILL.md"
LANG_DIR = MUTATION_TESTING / "references" / "languages"
CSHARP = LANG_DIR / "csharp-stryker-net.md"
MUTATION_KILL_AGENT = PLUGIN_ROOT / "agents" / "mutation-kill.md"


def _text() -> str:
    return SKILL.read_text()


def _csharp_text() -> str:
    return CSHARP.read_text()


def _output_format_section() -> str:
    # Ignores ## headings inside fenced code blocks (the ```markdown
    # example contains "## Mutation Testing Results" etc.).
    return section_outside_code(_text(), r"^## Output format")


def _machine_readable_section() -> str:
    return section(
        _text(),
        r"^## Machine-readable output",
        boundary_pattern=r"^## ",
        include_start_line=False,
    )


def _step_4_section() -> str:
    return section(
        _text(), r"^## Step 4", boundary_pattern=r"^## ", include_start_line=False
    )


# --- Slice 1 · AC-1: honest score above claimed score in Output format -------


def test_skill_honest_score_line_appears_above_claimed_score_line_in_output_format():
    lines = _output_format_section().splitlines()
    honest_idx = next((i for i, ln in enumerate(lines) if "Honest score" in ln), None)
    claimed_idx = next((i for i, ln in enumerate(lines) if "Claimed score" in ln), None)
    assert honest_idx is not None
    assert claimed_idx is not None
    assert honest_idx < claimed_idx


# --- Slice 1 · AC-2: schema example carries the five new fields --------------


# --- Slice 1 · AC-3: formulas documented next to the schema ------------------


def test_skill_schema_section_shows_the_honest_score_formula():
    assert grep(
        r"honest_score[[:space:]]*=[[:space:]]*Killed[[:space:]]*/[[:space:]]*"
        r"\(Killed[[:space:]]*\+[[:space:]]*Survived[[:space:]]*\+[[:space:]]*NoCoverage\)",
        _machine_readable_section(),
    )


def test_skill_schema_section_shows_the_claimed_score_formula():
    assert grep(
        r"claimed_score[[:space:]]*=[[:space:]]*\(Killed[[:space:]]*\+[[:space:]]*Timeout\)"
        r"[[:space:]]*/[[:space:]]*\(Killed[[:space:]]*\+[[:space:]]*Survived[[:space:]]*\+"
        r"[[:space:]]*Timeout[[:space:]]*\+[[:space:]]*NoCoverage\)",
        _machine_readable_section(),
    )


# --- Slice 1 · AC-4: schema_version stays at 1 -------------------------------


def test_skill_schema_version_stays_at_1_no_bump_to_2_anywhere():
    assert not grep(r'"schema_version"[[:space:]]*:[[:space:]]*2', _text())


# --- Slice 1 · AC-5: timeout warning defined and remediation named ----------


def test_skill_schema_section_names_the_timeout_warning_threshold_0_05_5_pct():
    assert grep(
        r"timeout_pct[[:space:]]*>[[:space:]]*0\.05", _machine_readable_section()
    )


# --- Slice 1 · AC-6: emitting-adapters list ---------------------------------
#
# These tests must guard the AC-6 "Emitting adapters" paragraph, NOT the
# pre-existing native-report cross-link that happens to also name the
# adapters. Scope each check to a window that starts at the "Emitting
# adapters" heading in the Machine-readable output section.


def test_skill_emitting_adapters_paragraph_exists_in_the_schema_section():
    assert grep(r"[Ee]mitting adapters", _machine_readable_section())


def _paragraph_window(
    section: str, marker: str | Iterable[str], *, bounded: bool = True
) -> str:
    """Find `marker` in `section` and return the window from that point.

    `marker` accepts either a single string or an iterable of candidate
    strings; candidates are tried in order and the first match wins.

    `bounded=True`: sliced at the next blank line (paragraph boundary) —
    the shape `_line_clustering_window`/`_skip_static_mutants_window` use.
    `bounded=False`: returned from the found marker to the end of
    `section`, with no blank-line truncation — the shape
    `_emitting_adapters_window` uses.

    Raises AssertionError naming the marker(s) when none is found.
    """
    candidates = (marker,) if isinstance(marker, str) else tuple(marker)
    idx = None
    for candidate in candidates:
        found = section.find(candidate)
        if found != -1:
            idx = found
            break
    assert idx is not None, f"no candidate marker found in section: {candidates!r}"
    if bounded:
        return section[idx:].split("\n\n", 1)[0]
    return section[idx:]


def _emitting_adapters_window() -> str:
    return _paragraph_window(
        _machine_readable_section(),
        ("Emitting adapters", "emitting adapters"),
        bounded=False,
    )


# Each adapter the "Emitting adapters" paragraph names, and the language
# reference that documents it.
_ADAPTER_LANGUAGE_REFERENCES = {
    "Stryker.NET": "csharp-stryker-net.md",
    "pitest": "java-pitest.md",
    "mutmut": "python-mutmut.md",
    "go-mutesting": "go-go-mutesting.md",
}


def test_skill_emitting_adapters_paragraph_names_only_adapters_with_a_language_reference():
    window = _emitting_adapters_window()
    for adapter, reference in _ADAPTER_LANGUAGE_REFERENCES.items():
        assert adapter in window, f"{adapter} missing from the Emitting adapters window"
        assert (LANG_DIR / reference).is_file(), f"{reference} does not exist"


# --- Slice 1 · AC-7: NoCoverage is a first-class triage category ------------


def test_skill_step_4_recommended_work_order_lists_nocoverage_before_survived():
    # Find the "Recommended work order" prose in Step 4 and check ordering
    # by line number.
    lines = _step_4_section().splitlines()
    order_start = next(
        (i for i, ln in enumerate(lines) if "Recommended work order" in ln), None
    )
    assert order_start is not None
    nocov_idx = next(
        (i for i in range(order_start, len(lines)) if "NoCoverage" in lines[i]), None
    )
    surv_idx = next(
        (i for i in range(order_start, len(lines)) if "Survived" in lines[i]), None
    )
    assert nocov_idx is not None
    assert surv_idx is not None
    assert nocov_idx < surv_idx


# --- Slice 1 · AC-8: mutation-type-aware sub-section ------------------------


def test_skill_step_4_has_a_mutation_type_aware_sub_section():
    assert grep(r"^### .*[Mm]utation-type-aware", _step_4_section())


def _mutation_type_aware_section() -> str:
    return section(
        _text(),
        r"^### .*[Mm]utation-type-aware",
        boundary_pattern=r"^### ",
        include_start_line=False,
    )


# --- Slice 1 · AC-9: language-agnostic probe file selection in Step 2 -------


def _step_2_section() -> str:
    return section(
        _text(), r"^## Step 2", boundary_pattern=r"^## ", include_start_line=False
    )


def test_skill_step_2_has_a_probe_file_selection_sub_section():
    assert grep(r"^### .*[Pp]robe file selection", _step_2_section())


def _probe_file_selection_section() -> str:
    return section(
        _text(),
        r"^### .*[Pp]robe file selection",
        boundary_pattern=r"^#{2,3} ",
        include_start_line=False,
    )


def test_skill_probe_selection_names_the_highest_existing_score_rule():
    s = _probe_file_selection_section()
    assert grep(r"[Hh]ighest", s)
    assert "score" in s


def test_skill_probe_selection_lists_generated_code_dtos_and_near_zero_coverage_as_anti_patterns():
    s = _probe_file_selection_section()
    assert grep(r"[Gg]enerated", s)
    assert "DTO" in s
    assert grep(r"[Cc]overage", s)


# --- Slice 2 · AC-10: C#-specific probe avoidance in the language reference -


def test_csharp_reference_has_a_probe_file_selection_sub_section():
    assert grep(r"^### .*[Pp]robe file selection", _csharp_text())


def _csharp_probe_file_selection_section() -> str:
    return section_outside_code(
        _csharp_text(),
        r"^### .*[Pp]robe file selection",
        boundary_pattern=r"^#{2,3} ",
    )


def test_csharp_probe_avoidance_names_grpc_protobuf_objectinitializer_compileerror_failure_mode():
    s = _csharp_probe_file_selection_section()
    assert grep(r"(gRPC|Protobuf)", s)
    assert "ObjectInitializer" in s
    assert "CompileError" in s


def test_csharp_probe_avoidance_names_caching_standard_mutation_level_failure_mode():
    s = _csharp_probe_file_selection_section()
    assert grep(r"[Cc]aching", s)
    assert "Standard" in s


# --- Issue #1369: "accepted" survivor status + reason + dual raw/adjusted
# score ------------------------------------------------------------------


def test_skill_schema_documents_the_accepted_status_mutation_report_reads():
    script = (MUTATION_TESTING / "scripts" / "mutation_report.py").read_text()
    assert 'ACCEPTED_STATIC_ENTRY_STATUS = "accepted"' in script
    assert '"accepted"' in _machine_readable_section()


def test_skill_names_the_additional_timeout_option_the_retry_script_raises():
    script = (MUTATION_TESTING / "scripts" / "stryker_timeout_retry.py").read_text()
    assert "additional-timeout" in script
    assert "additional-timeout" in _text()


def test_csharp_probe_file_section_points_at_the_existing_skill_md_step_2_heading():
    s = _csharp_probe_file_selection_section()
    assert "SKILL.md" in s
    assert "Step 2" in s
    assert grep(r"^## Step 2", _text())


def test_skill_schema_requires_a_reason_string_on_accepted_and_equivalent_entries():
    s = _machine_readable_section()
    assert grep(r"reason", s, ignore_case=True)
    assert grep(r"equivalent.{0,80}reason|reason.{0,80}equivalent", s, ignore_case=True)
    assert grep(r"accepted.{0,80}reason|reason.{0,80}accepted", s, ignore_case=True)


def test_skill_callers_must_filter_accepted_alongside_equivalent():
    s = _machine_readable_section()
    assert grep(
        r"filter.+equivalent.+accepted|equivalent.+accepted.+filter",
        s,
        ignore_case=True,
    )


def test_skill_schema_section_shows_the_raw_score_and_adjusted_score_formulas():
    s = _machine_readable_section()
    assert grep(
        r"raw_score[[:space:]]*=[[:space:]]*Killed[[:space:]]*/[[:space:]]*"
        r"\(Killed[[:space:]]*\+[[:space:]]*Survived[[:space:]]*\+[[:space:]]*NoCoverage\)",
        s,
    )
    assert grep(
        r"adjusted_score[[:space:]]*=[[:space:]]*Killed[[:space:]]*/[[:space:]]*"
        r"\(Killed[[:space:]]*\+[[:space:]]*\(Survived[[:space:]]*-[[:space:]]*Accepted\)"
        r"[[:space:]]*\+[[:space:]]*NoCoverage\)",
        s,
    )


# --- Issue #1906/#1912 Slice 1 Step 1.2: mirror mutation-kill.md's
# line-clustering instruction in the Step 4 triage guidance -----------------
#
# These tests must guard the "Cluster survivors by source line" paragraph
# specifically, NOT anywhere else in the whole (~87-line) Step 4 section —
# a future edit could add an unrelated `mutation-kill.md` mention elsewhere
# in Step 4 and still leave this guard green even if the clustering
# paragraph's own cross-link were deleted. Same hazard, same fix, as the
# "Emitting adapters" window above.


def _line_clustering_window() -> str:
    # Bound by the paragraph itself (next blank line), not a fixed char
    # count — a fixed count has near-zero slack against future trims of
    # this paragraph and risks silently re-widening into the next section.
    return _paragraph_window(_step_4_section(), "Cluster survivors by source line")


def test_skill_step_4_references_line_clustering_approach():
    w = _line_clustering_window()
    assert grep(r"[Cc]luster", w)
    assert "survivors-per-line descending" in w
    assert "not total mutants-per-line" in w


def test_skill_step_4_line_clustering_matches_mutation_kill_no_merge_rule():
    # #1937 round-1 review (domain-review finding): the old "same or
    # adjacent source line" grouping rule contradicted mutation-kill.md's
    # actual survivors_by_line() behavior (exact line only). Pin the
    # corrected statement instead — clustering is by exact line, and
    # adjacent-line merging is explicitly the reader's own judgment call,
    # not something the tool performs.
    w = _line_clustering_window()
    assert grep(r"survivors_by_line\(\)", w)
    assert grep(r"no adjacent-line merging is performed", w)
    assert grep(r"ties broken by line ascending", w)


# --- Issue #1906/#1912 Slice 2 Step 2.3: cross-reference
# --skip-static-mutants in Step 2 -------------------------------------------


def _skip_static_mutants_window() -> str:
    """Correctness-review finding (build, Slice 2): the prior version of
    this window scoped to the whole ~39-line Step 2 section (which also
    contains the Capturing-run-output and Probe-file-selection
    subsections), so a future edit adding an unrelated mutation-kill.md
    reference elsewhere in Step 2 could keep these tests green even if the
    --skip-static-mutants paragraph itself lost its cross-links. Scope to
    the paragraph specifically, mirroring _emitting_adapters_window()."""
    return _paragraph_window(_step_2_section(), "--skip-static-mutants")


def _linked_markdown_files(window: str) -> set[Path]:
    """Resolve each `[..](relative.md#anchor)` link in `window` against the
    skill directory."""
    return {
        (MUTATION_TESTING / target).resolve()
        for target in re.findall(r"\]\(([^)#\s]+\.md)(?:#[^)\s]*)?\)", window)
    }


def test_skill_step_2_skip_static_mutants_flag_is_documented_in_the_mutation_kill_agent():
    flag = "--skip-static-mutants"
    assert flag in _step_2_section()
    assert flag in MUTATION_KILL_AGENT.read_text()


def test_skip_static_mutants_paragraph_links_to_existing_mutation_kill_and_javascript_stryker_docs():
    linked = _linked_markdown_files(_skip_static_mutants_window())
    assert {path.name for path in linked} >= {
        "mutation-kill.md",
        "javascript-stryker.md",
    }
    assert all(path.is_file() for path in linked)


def test_line_clustering_paragraph_links_to_an_existing_mutation_kill_doc():
    linked = _linked_markdown_files(_line_clustering_window())
    assert {path.name for path in linked} >= {"mutation-kill.md"}
    assert all(path.is_file() for path in linked)


# --- Issue #1927 Slice 2 Step 2.1: _paragraph_window itself ----------------


def test_paragraph_window_bounded_raises_when_marker_absent():
    with pytest.raises(AssertionError, match=re.escape("does-not-exist")):
        _paragraph_window("no markers here at all", "does-not-exist")


def test_paragraph_window_unbounded_multi_candidate_raises_when_none_present():
    with pytest.raises(
        AssertionError,
        match=re.escape("does-not-exist") + ".*" + re.escape("also-does-not-exist"),
    ):
        _paragraph_window(
            "no markers here at all",
            ("does-not-exist", "also-does-not-exist"),
            bounded=False,
        )


def test_paragraph_window_bounded_stops_at_first_blank_line():
    assert _paragraph_window("A\n\nB\n\nC", "A") == "A"


def test_paragraph_window_unbounded_runs_to_end_of_section():
    assert _paragraph_window("A\n\nB", "A", bounded=False) == "A\n\nB"


def test_paragraph_window_multi_candidate_falls_back_to_second_candidate():
    assert (
        _paragraph_window("B section here", ("A", "B"), bounded=False)
        == "B section here"
    )


def test_skip_static_mutants_window_docstring_preserved():
    normalized_doc = re.sub(r"\s+", " ", _skip_static_mutants_window.__doc__)
    assert "the prior version of this window scoped to the whole" in normalized_doc


# --- Issue #1910 Slice 5 Step 5.1: named equivalent-mutant taxonomy
# reference section in Step 4 -----------------------------------------------

NAMED_EQUIVALENT_PATTERNS = (
    "truthiness-coercion-no-op",
    "dead-initializer-overwritten-before-read",
    "short-circuit-makes-downstream-unreachable",
    "duplicate-case-bodies",
    "default-value-never-observably-read",
    "boolean-algebra-domination",
    "unread-emission-value",
)


def _named_equivalent_patterns_section() -> str:
    return section(
        _text(),
        r"^### .*[Nn]amed equivalent-mutant patterns",
        boundary_pattern=r"^### ",
        include_start_line=False,
    )


def test_skill_step_4_has_a_named_equivalent_mutant_patterns_sub_section():
    assert grep(r"^### .*[Nn]amed equivalent-mutant patterns", _step_4_section())


def test_skill_named_equivalent_patterns_section_names_all_seven_patterns():
    s = _named_equivalent_patterns_section()
    for pattern in NAMED_EQUIVALENT_PATTERNS:
        assert pattern in s


def test_skill_named_equivalent_patterns_section_precedes_weak_vs_strong_test_patterns():
    lines = _step_4_section().splitlines()
    named_idx = next(
        (
            i
            for i, ln in enumerate(lines)
            if ln.startswith("### ") and "Named equivalent-mutant patterns" in ln
        ),
        None,
    )
    weak_idx = next(
        (
            i
            for i, ln in enumerate(lines)
            if ln.startswith("### ") and "Weak vs strong test patterns" in ln
        ),
        None,
    )
    assert named_idx is not None
    assert weak_idx is not None
    assert named_idx < weak_idx


# contract-pin: schema-field: "honest_score" key of the --emit-json envelope that mutation-kill and test-improve phase 5 read
def test_skill_machine_readable_output_schema_names_honest_score():
    assert '"honest_score"' in _machine_readable_section()


# contract-pin: schema-field: "claimed_score" key of the --emit-json envelope, defined in knowledge/mutation-score-formulas.md
def test_skill_machine_readable_output_schema_names_claimed_score():
    assert '"claimed_score"' in _machine_readable_section()


# contract-pin: schema-field: "timeout_pct" key of the --emit-json envelope that /mutation-testing callers read
def test_skill_machine_readable_output_schema_names_timeout_pct():
    assert '"timeout_pct"' in _machine_readable_section()


# contract-pin: schema-field: "no_coverage" key of the --emit-json envelope that /mutation-testing callers read
def test_skill_machine_readable_output_schema_names_no_coverage():
    assert '"no_coverage"' in _machine_readable_section()


# contract-pin: schema-field: "timeout_warning" key of the --emit-json envelope that /mutation-testing callers read
def test_skill_machine_readable_output_schema_names_timeout_warning():
    assert '"timeout_warning"' in _machine_readable_section()


# contract-pin: schema-field: Stryker.NET mutatorName values that mutation_report.py reads as the survivor operator
def test_type_aware_guidance_covers_string_objectinitializer_equality_specific_assertion():
    s = _mutation_type_aware_section()
    assert "String" in s
    assert "ObjectInitializer" in s
    assert "Equality" in s


# contract-pin: schema-field: Stryker.NET mutatorName values that mutation_report.py reads as the survivor operator
def test_type_aware_guidance_names_guard_and_directs_to_unit_test_invoking_the_guarded_method_directly():
    s = _mutation_type_aware_section()
    assert "Guard" in s
    assert "directly" in s


# contract-pin: schema-field: Stryker.NET mutatorName values that mutation_report.py reads as the survivor operator
def test_type_aware_guidance_names_statement_block_and_states_a_stronger_assertion_cannot_kill_them():
    s = _mutation_type_aware_section()
    assert "Statement" in s
    assert "Block" in s
    assert "cannot kill" in s


def test_skill_step_4_triage_table_has_a_nocoverage_row_for_a_status_mutation_report_counts():
    report = (MUTATION_TESTING / "scripts" / "mutation_report.py").read_text()
    assert "NoCoverage" in report
    assert r"| **NoCoverage** |" in _step_4_section()
