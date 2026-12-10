"""Contract checks for /code-review's bounded dispatch waves and its
dispatch-failure handling.

Step 4 routes wave sizing, the dispatched-vs-returned comparison and the
dispatch-failure boundary event through shipped scripts. The checks here read
each documented invocation and confirm the script exists and lists every flag
the skill passes it, that the documented default matches the script's own
constant, and that the `dispatchFailures` field and its gate-blocking rules
stay documented where `/pr` and the gate read them.
"""

from __future__ import annotations

import re
import sys

from skill_doc_helpers import (
    PLUGIN_ROOT,
    collapsed,
    flag_listed_in_help,
    help_text,
    option_flags,
    section,
)

CODE_REVIEW = (PLUGIN_ROOT / "skills" / "code-review" / "SKILL.md").read_text(
    encoding="utf-8"
)
OUTPUT_FORMAT = (PLUGIN_ROOT / "skills" / "code-review" / "output-format.md").read_text(
    encoding="utf-8"
)

_STEP4 = section(
    CODE_REVIEW, r"^### 4\. Run each enabled agent", boundary_pattern=r"^### 5\. "
)
_STEP5 = section(
    CODE_REVIEW, r"^### 5\. Aggregate results", boundary_pattern=r"^#### 5a\. "
)
_STEP9 = section(
    CODE_REVIEW, r"^### 9\. Write pre-commit gate file", boundary_pattern=r"^### \d"
)

_SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "code-review" / "scripts"
sys.path.insert(0, str(_SCRIPTS_DIR))
import dispatch_waves

sys.path.insert(0, str(PLUGIN_ROOT / "scripts" / "lib"))
import review_roster

REVIEW_TEMPLATE = (PLUGIN_ROOT / "knowledge" / "review-template.md").read_text(
    encoding="utf-8"
)


def _assert_step4_flags_are_listed_by_help(script_name):
    """Step 4's command for `script_name` names a script that exists and
    passes only flags that script's `--help` lists. Returns its help text."""
    match = re.search(
        rf'"\$\{{?CLAUDE_PLUGIN_ROOT\}}?/([^"]*{re.escape(script_name)})"([^\n]*)',
        _STEP4,
    )
    assert match, f"Step 4 has no command running {script_name}"
    script, arguments = match.groups()
    assert (PLUGIN_ROOT / script).is_file(), script
    flags = sorted(option_flags(arguments))
    assert flags, f"Step 4 passes no flags to {script_name}"
    output = help_text(script)
    for flag in flags:
        assert flag_listed_in_help(flag, output), f"{script} --help lacks {flag}"
    return output


def test_step4_dispatch_waves_command_names_an_existing_script_and_listed_flags():
    _assert_step4_flags_are_listed_by_help("dispatch_waves.py")


def test_step4_documented_env_var_is_the_one_the_script_reads():
    match = re.search(r"overridable with `([A-Z_]+)`", _STEP4)
    assert match, "Step 4 names no override env var"
    assert match.group(1) == dispatch_waves.MAX_PARALLEL_ENV_VAR
    assert dispatch_waves.resolve_max_parallel({match.group(1): "3"}) == 3


def test_step4_default_matches_the_scripts_actual_constant():
    # Drift guard: the prose default and the script's DEFAULT_MAX_PARALLEL
    # must agree, checked against the live value rather than assumed.
    match = re.search(r"defaults to \*\*(\d+)\*\*", _STEP4)
    assert match, "Step 4 documents no default"
    assert int(match.group(1)) == dispatch_waves.DEFAULT_MAX_PARALLEL
    assert (
        dispatch_waves.resolve_max_parallel({}) == dispatch_waves.DEFAULT_MAX_PARALLEL
    )


def test_step4_dispatch_reconcile_command_names_an_existing_script_and_listed_flags():
    _assert_step4_flags_are_listed_by_help("dispatch_reconcile.py")


def test_step4_boundary_event_command_names_an_existing_script_and_a_valid_event():
    output = _assert_step4_flags_are_listed_by_help("boundary_events.py")
    event = re.search(r"--event ([a-z-]+)", _STEP4)
    assert event, "Step 4 passes no --event value"
    assert event.group(1) == "dispatch-failure"
    assert flag_listed_in_help(event.group(1), output), "--event rejects the value"


# PR gate (hooks/lib/pr_review_evidence.py _dispatch_failure_verdict) vetoes on a dispatch-failure event, so a recovered dispatch must never emit one
# contract-pin: fix:93420aab
def test_step4_recovered_dispatch_never_emits_the_event():
    # Anchored to the guarantee, not a bare tool name: a rewrite that drops it
    # must fail here even if "dispatch-failure" still appears elsewhere.
    assert "never reaches the dispatch-failure emission point" in _STEP4
    assert "no `dispatch-failure` boundary event is ever emitted for it" in _STEP4


# contract-pin: path: ACCEPTED-RISKS.md suppression (code-review Step 5a) and health scoring must never see a dispatchFailures entry
def test_step5_dispatch_failures_never_enter_scoring_or_suppression():
    lowered = collapsed(_STEP5).lower()
    assert "never enter accepted-risks suppression or health scoring" in lowered


# /pr --json gate (skills/pr/SKILL.md) reads only overall, so the aggregate must force "fail" on dispatchFailures
# contract-pin: fix:338c1fa2
def test_step5_forces_overall_fail_when_dispatch_failures_present():
    # This is the fix for the --json blind spot: step 9's gate never runs
    # under --json, so /pr (which reads only overall/status) needs the
    # aggregate itself to refuse a "pass" while a lens never ran.
    assert 'forces `overall: "fail"`' in _STEP5
    assert "skipped entirely under `--json`" in _STEP5


# pr gate reads .pr-review-passed (hooks/pre_pr_review.py); dispatchFailures must block writing it
# contract-pin: fix:338c1fa2
def test_step9_treats_dispatch_failures_as_gate_blocking():
    assert "dispatchFailures" in _STEP9
    lowered = collapsed(_STEP9).lower()
    assert (
        "do not write `.review-passed`" in lowered or "must not be written" in lowered
    )


# contract-pin: schema-field: dispatchFailures key in --json output; read by skills/code-review/scripts/ledger.py --resume
def test_output_format_documents_dispatch_failures_field():
    assert '"dispatchFailures"' in OUTPUT_FORMAT
    assert "attempts" in OUTPUT_FORMAT
    assert "always present" in OUTPUT_FORMAT.lower()


def test_dispatch_failure_entry_keys_documented_in_step4_match_the_roster_gate_entry():
    match = re.search(r"`\{(agentName[^}`]*)\}`", _STEP4)
    assert match, "Step 4 documents no dispatchFailures entry"
    documented = {key.split(":")[0].strip() for key in match.group(1).split(",")}
    emitted = review_roster._sql_gate_error("m")["dispatchFailure"]
    assert documented == set(emitted)
    assert "status" not in documented


# /pr --json gate (skills/pr/SKILL.md) reads only overall; output-format must say dispatchFailures forces "fail"
# contract-pin: fix:338c1fa2
def test_output_format_forces_overall_fail_on_dispatch_failures():
    assert 'forces `overall: "fail"`' in OUTPUT_FORMAT


def _dispatch_failures_heading() -> str:
    named = re.search(r"`(## [A-Z][\w ]+)` section renders only", _STEP4)
    assert named, "Step 4 names no dispatch-failures report section"
    return named.group(1)


def test_output_format_summary_template_has_the_dispatch_failures_heading_step4_names():
    headings = re.findall(r"^## .+$", OUTPUT_FORMAT, flags=re.MULTILINE)
    assert _dispatch_failures_heading() in headings


def test_review_template_has_the_dispatch_failures_heading_step4_names():
    headings = re.findall(r"^## .+$", REVIEW_TEMPLATE, flags=re.MULTILINE)
    assert _dispatch_failures_heading() in headings


def test_aggregated_sample_carries_dispatch_failures_key():
    # The worked example is what an emitter mimics — an "always present" key
    # missing from it is exactly the drift the field's own paragraph warns
    # against.
    import json

    sample = json.loads(
        (
            PLUGIN_ROOT
            / "skills"
            / "code-review"
            / "examples"
            / "aggregated-sample.json"
        ).read_text(encoding="utf-8")
    )
    assert "dispatchFailures" in sample
    assert sample["dispatchFailures"] == []


def _heading_slugs(markdown):
    headings = re.findall(r"^#+ (.+)$", markdown, flags=re.MULTILINE)
    return {
        re.sub(r"[^a-z0-9 -]", "", heading.lower()).strip().replace(" ", "-")
        for heading in headings
    }


def test_status_values_links_resolve_to_a_heading_in_the_output_contract():
    # review-agent-output-contract.md is the single source of truth for the
    # skip status; the two other sites link to it rather than restate it.
    contract = (
        PLUGIN_ROOT / "knowledge" / "review-agent-output-contract.md"
    ).read_text(encoding="utf-8")
    slugs = _heading_slugs(contract)
    for name, doc in (("output-format.md", OUTPUT_FORMAT), ("SKILL.md", CODE_REVIEW)):
        anchors = re.findall(r"review-agent-output-contract\.md#([\w-]+)", doc)
        assert anchors, f"{name} links no output-contract anchor"
        assert set(anchors) == {"status-values"}, f"{name} links {set(anchors)}"
        for anchor in anchors:
            assert anchor in slugs, f"{name} links a missing heading: #{anchor}"
