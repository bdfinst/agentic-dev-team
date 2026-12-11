"""The REST reference docs of the contract-testing skill, read against each
other and against the shipped scripts: the consumer-spec stop, the spec patch,
the printed pipeline commands, the X-1 and X-2 checks, the interface-only rule,
the shared examples, and the consumer request and tolerance checks.

No test runs a contract tool. The tests read tables and transcripts that the
docs hold and check that they agree, and they run the shipped tree check and
the printed X-2 command.
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest
from contract_testing_git_fixture import commit_all, init_repo, isolate_git_env
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    fenced_blocks,
    h2_section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))
from contract_report import main

REFERENCES = PLUGIN_ROOT / "skills" / "contract-testing" / "references"
REST = REFERENCES / "rest"
BLOCKED = "contract-testing-result: blocked"


def read(path) -> str:
    return path.read_text(encoding="utf-8")


def ticked(cell: str) -> str:
    return cell.strip().strip("`")


CONSUMER_SPEC = read(REST / "consumer-spec.md")
SPEC_PATCH = read(REFERENCES / "spec-patch.md")
PIPELINE = read(REST / "pipeline-commands.md")
CONSUMER_TESTS = read(REST / "consumer-tests.md")
PROVIDER_TESTS = read(REST / "provider-tests.md")
LINT_RULES = read(REST / "lint-rules.md")
PROFILE = read(REFERENCES / "profiles" / "rest.md")


# --- the consumer-spec stop ----------------------------------------------------


def stop_transcripts() -> list[list[str]]:
    blocks = fenced_blocks(CONSUMER_SPEC, "text")
    return [b.strip().splitlines() for b in blocks if b.startswith("[consumer spec]")]


def stop_hints() -> dict[str, str]:
    """Each state line, with its `<value>` as a pattern, to its fix hint."""
    rows = table_rows(h2_section(CONSUMER_SPEC, "Consumer-spec stop"))
    return {ticked(r["State line"]): ticked(r["Fix hint"]) for r in rows}


def state_pattern(state: str) -> re.Pattern[str]:
    return re.compile("^" + re.escape(state).replace("<value>", ".+") + "$")


def groups(lines: list[str]) -> list[tuple[str, str]]:
    """The (state line, Fix line) pairs between the header and the footer."""
    body = lines[1:]
    pairs = []
    for index, line in enumerate(body):
        if line.startswith("  Fix: "):
            pairs.append((body[index - 1], line.strip()[len("Fix: ") :]))
    return pairs


def test_the_stop_documents_at_least_two_transcripts():
    assert len(stop_transcripts()) >= 2


@pytest.mark.parametrize("lines", stop_transcripts(), ids=lambda l: l[0])
def test_a_stop_transcript_counts_its_groups_and_ends_blocked(lines):
    header = re.fullmatch(r"\[consumer spec\] (\d) of 2 inputs missing", lines[0])
    assert header, lines[0]
    missing = int(header.group(1))
    assert len(groups(lines)) == missing
    assert f"Inputs missing: {missing}." in lines[-3]
    assert lines[-1] == BLOCKED


@pytest.mark.parametrize("lines", stop_transcripts(), ids=lambda l: l[0])
def test_each_stop_group_gives_the_fix_hint_of_its_state(lines):
    hints = stop_hints()
    for state, fix in groups(lines):
        matching = [s for s in hints if state_pattern(s).match(state)]
        assert matching, f"no state row for {state!r}"
        assert hints[matching[0]] == fix


@pytest.mark.parametrize("lines", stop_transcripts(), ids=lambda l: l[0])
def test_the_rerun_command_of_a_stop_names_both_inputs(lines):
    rerun = next(line for line in lines if line.startswith("Next: "))
    for argument in ("--provider-spec", "--spec-version"):
        assert argument in rerun


def test_a_floating_spec_version_is_never_copied_into_the_rerun_command():
    section = h2_section(CONSUMER_SPEC, "Inputs")
    match = re.search(r"The names are (.+?)\. A tag", section, re.DOTALL)
    assert match, "the Inputs section no longer lists the floating names"
    floating = set(re.findall(r"`(\w+)`", match.group(1)))
    assert floating
    for lines in stop_transcripts():
        rerun = next(line for line in lines if line.startswith("Next: "))
        assert not any(f'"{name}"' in rerun for name in floating)


# --- the spec patch ------------------------------------------------------------


def lint_rule_names() -> set[str]:
    return {ticked(r["Rule"]) for r in table_rows(h2_section(LINT_RULES, "Rules"))}


def test_the_spec_patch_fixes_every_lint_rule_except_the_request_exception():
    fixed = {ticked(r["Rule"]) for r in table_rows(h2_section(SPEC_PATCH, "Fixes"))}
    assert fixed == lint_rule_names() - {"request-schemas-stay-open"}


def approval_rows() -> list[dict[str, str]]:
    return table_rows(h2_section(SPEC_PATCH, "Approval"))


def test_only_an_approved_and_applicable_patch_changes_the_spec():
    changed = {
        r["Run"]: r["Spec"]
        for r in approval_rows()
        if r["Spec"] not in {"Unchanged", "Byte-identical"}
    }
    assert list(changed) == ["`apply`, patch applies"]


def test_an_unattended_run_leaves_the_spec_byte_identical():
    unattended = [r for r in approval_rows() if r["Run"].startswith("Unattended")]
    assert [r["Spec"] for r in unattended] == ["Byte-identical"]


def test_no_outcome_of_the_spec_patch_writes_a_test():
    assert {r["Tests"] for r in approval_rows()} == {"None"}


def test_the_spec_patch_transcript_lists_only_rules_that_have_a_fix():
    fixed = {ticked(r["Rule"]) for r in table_rows(h2_section(SPEC_PATCH, "Fixes"))}
    (lines,) = [
        b.strip().splitlines()
        for b in fenced_blocks(SPEC_PATCH, "text")
        if b.startswith("[spec patch]")
    ]
    header = re.fullmatch(r"\[spec patch\] \d+ hunks in (\d+) rules", lines[0])
    listed = [
        re.sub(r" \(\d+\)$", "", l) for l in lines[1:] if re.search(r" \(\d+\)$", l)
    ]
    assert int(header.group(1)) == len(listed)
    assert set(listed) <= fixed
    assert lines[-1] == BLOCKED


@pytest.fixture
def spec_repo(tmp_path, monkeypatch):
    isolate_git_env(monkeypatch)
    root = tmp_path / "repo"
    root.mkdir()
    init_repo(root)
    (root / "openapi.yaml").write_text("openapi: 3.0.3\n", encoding="utf-8")
    commit_all(root)
    return root


def tree_check(root, record, capsys, *allowed) -> int:
    capsys.readouterr()
    flags = [part for name in allowed for part in ("--allow", name)]
    return main(["tree", "verify", str(root), str(record), *flags])


def test_a_spec_change_with_no_allow_is_a_hard_error_and_with_allow_passes(
    spec_repo, tmp_path, capsys
):
    record = tmp_path / "tree.json"
    assert main(["tree", "record", str(spec_repo), str(record)]) == 0
    patch = spec_repo / "openapi.contract-patch.diff"
    patch.write_text("--- a/openapi.yaml\n+++ b/openapi.yaml\n", encoding="utf-8")

    assert tree_check(spec_repo, record, capsys, "openapi.contract-patch.diff") == 0

    (spec_repo / "openapi.yaml").write_text("openapi: 3.1.0\n", encoding="utf-8")
    assert tree_check(spec_repo, record, capsys, "openapi.contract-patch.diff") == 1
    assert "openapi.yaml" in capsys.readouterr().out
    allowed = ("openapi.contract-patch.diff", "openapi.yaml")
    assert tree_check(spec_repo, record, capsys, *allowed) == 0


# --- the printed pipeline commands ---------------------------------------------


def gating_test_types() -> set[str]:
    rows = table_rows(h2_section(PROFILE, "Test types"))
    return {r["Test type"] for r in rows if r["Gating"] == "pre-merge"}


def printed_test_types() -> set[str]:
    rows = table_rows(h2_section(PIPELINE, "Pre-merge commands"))
    return {r["Test type"] for r in rows}


def test_the_skill_prints_one_command_source_for_each_gating_test_type():
    assert printed_test_types() == gating_test_types()


def test_the_live_provider_check_is_scheduled_and_has_no_premerge_source():
    scheduled = [
        r
        for r in table_rows(h2_section(PROFILE, "Test types"))
        if r["Gating"] != "pre-merge"
    ]
    assert [r["Test type"] for r in scheduled] == ["Live provider check"]
    assert "Live provider check" not in printed_test_types()


def test_a_changed_pipeline_file_is_a_hard_error_even_when_named_by_allow(
    spec_repo, tmp_path, capsys
):
    workflow = spec_repo / ".github" / "workflows" / "ci.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("steps: []\n", encoding="utf-8")
    commit_all(spec_repo)
    record = tmp_path / "tree.json"
    assert main(["tree", "record", str(spec_repo), str(record)]) == 0
    workflow.write_text("steps: [x]\n", encoding="utf-8")

    assert tree_check(spec_repo, record, capsys, ".github/workflows/ci.yml") == 1


# --- the X-1 and X-2 checks ----------------------------------------------------


def platform_rows() -> list[dict[str, str]]:
    return table_rows(PIPELINE[PIPELINE.index("### Platforms") :])


def test_every_platform_gives_a_trigger_and_both_cross_cutting_cells():
    rows = platform_rows()
    assert rows[-1]["Platform"] == "any CI platform"
    for row in rows:
        for column in ("Trigger", "X-1 cell", "X-2 cell"):
            assert row[column].strip(), (row["Platform"], column)


def test_every_x2_cell_holds_the_command_placeholder_once():
    for row in platform_rows():
        assert row["X-2 cell"].count("<command>") == 1, row["Platform"]


def test_the_platforms_detect_distinct_paths():
    detected = [
        path
        for row in platform_rows()
        for path in re.findall(r"`([^`]+)`", row["Detect"])
    ]
    assert len(detected) == len(set(detected))


def x2_command() -> str:
    (block,) = fenced_blocks(PIPELINE, "x2-command")
    return block.strip()


def run_x2(consumer: str, provider: str) -> int:
    command = x2_command()
    command = command.replace("<consumer spec version>", consumer)
    command = command.replace("<provider spec version>", provider)
    return subprocess.run(
        ["sh", "-c", command], check=False, capture_output=True, timeout=30
    ).returncode


def test_the_x2_command_fails_when_the_two_spec_versions_differ():
    assert run_x2("v1.4.0", "v1.4.0") == 0
    assert run_x2("v1.4.0", "v1.5.0") != 0


def test_the_report_lines_cover_the_two_checks_that_the_profile_names():
    lines = table_rows(PIPELINE[PIPELINE.index("| Check | Line |") :])
    assert [r["Check"] for r in lines[:2]] == ["X-1", "X-2"]
    assert {"X-1", "X-2"} <= set(
        re.findall(r"X-\d", h2_section(PROFILE, "Recommended checks"))
    )


# --- the consumer request and tolerance checks ---------------------------------


def checks() -> dict[str, dict[str, str]]:
    rows = table_rows(h2_section(CONSUMER_TESTS, "Checks"))
    return {ticked(r["Check"]): r for r in rows}


def variants() -> dict[str, dict[str, str]]:
    rows = table_rows(h2_section(CONSUMER_TESTS, "Tolerance tests"))
    return {ticked(r["Variant"]): r for r in rows}


def test_each_tolerance_variant_has_one_failing_client_check_of_its_name():
    expected = {f"client-rejects-{name}" for name in variants()}
    assert {c for c in checks() if c.startswith("client-")} == expected


def test_each_check_has_a_mutation_that_must_fail_it():
    mutated = {
        ticked(r["Expected failing check"])
        for r in table_rows(h2_section(CONSUMER_TESTS, "Mutations"))
    }
    assert mutated == set(checks())


def test_each_tolerance_variant_names_a_checklist_requirement_of_the_consumer_side():
    for row in variants().values():
        assert re.fullmatch(r"C-\d", row["Requirement"].strip())


def test_every_variant_is_reported_in_both_documented_outputs():
    reported = [
        [m for m in re.findall(r"^variant ([\w-]+):", b, re.MULTILINE)]
        for b in fenced_blocks(CONSUMER_TESTS, "text")
        if "variant " in b
    ]
    assert len(reported) == 2
    for names in reported:
        assert names == list(variants())


# --- the interface-only rule ---------------------------------------------------


def assertion_rows() -> list[dict[str, str]]:
    return table_rows(h2_section(CONSUMER_TESTS, "Interface only"))


def test_the_interface_rule_forbids_business_values_example_copies_and_status_codes():
    forbidden = [r["Assertion"] for r in assertion_rows() if r["Allowed"] == "No"]
    for subject in ("business logic", "example", "status code"):
        assert any(subject in row for row in forbidden), subject


def test_every_consumer_check_judges_what_the_client_sends_or_reads():
    assert all(name.startswith(("request-", "client-")) for name in checks())


def test_no_consumer_check_is_about_the_status_code_of_the_answer():
    for row in checks().values():
        assert "status code of the answer" not in row["Fails when"]


# --- the shared examples -------------------------------------------------------


def test_the_consumer_tests_point_at_the_provider_shared_example_rules():
    section = h2_section(CONSUMER_TESTS, "Shared examples")
    assert "provider-tests.md#shared-examples" in section
    assert h2_section(PROVIDER_TESTS, "Shared examples").strip()


def test_neither_doc_holds_a_test_file_that_repeats_an_example_body():
    bodies = {}
    for name, text in (("provider", PROVIDER_TESTS), ("consumer", CONSUMER_TESTS)):
        for block in fenced_blocks(text, "json"):
            bodies.setdefault(block.strip(), []).append(name)
    repeated = {b: who for b, who in bodies.items() if len(who) > 1}
    assert not repeated
