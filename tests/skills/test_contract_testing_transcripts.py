"""Recorded runtime transcripts of the contract-testing skill on the fixture
projects in `fixtures/contract_testing/`.

Provenance. Each transcript holds the report and the result line of one real
run on the pinned Microcks 1.16.0 (the runtime check of the build, Step 3.5): a
person ran the skill's steps by hand against a throwaway git repo, with Docker
and Maven, and saved the output. Nobody wrote or edited a transcript by hand,
so a change to one is a new recording, never a fix to make a test pass. The
transcripts are the only evidence that the report format works against a real
run, so a test that fails on one reports a defect in the skill or a stale
recording.

The java-rest transcripts record `tree verify` without `--generated-root`,
because they were recorded before that flag existed. A current run passes
`--generated-root <generated test dir>` for the directory that holds the
generated tests, or the tree check reports each new generated file as added.
The transcripts are not re-recorded for this: the rest of each run is unchanged.

Two kinds of test read them. Fixture-integrity tests check that the recording
is complete and clean: one transcript for each listed scenario, one result line,
no host path, and the same hash before and after a rerun. Behavior tests check
what the recording shows about the skill: the result line is the rollup of the
status table, a vacuous test names the mutation that passed, and a changed
production file is a hard error.

These tests read the saved files only. They start no container, so they run in
CI, where no container runtime exists."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

import pytest
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR, table_rows

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from contract_report import (
    INTERRUPTED_CLEAN,
    RESULT_PREFIX,
    TEST_STATUSES,
    TREE_CHANGED,
    rollup,
)

FIXTURES = Path(__file__).parent / "fixtures" / "contract_testing"
AUDIT_LOG = ".claude/metrics/config-changelog.jsonl"
CONSUMER_TEST = "src/test/java/example/orders/OrderConsumerContractTest.java"
PROVIDER_TEST = "src/test/java/example/orders/OrderProviderContractTest.java"
PRODUCTION_FILE = "src/main/java/example/orders/OrderClient.java"
IMAGE_REFERENCE = re.compile(
    r"quay\.io/microcks/microcks-uber:[\w.-]+@sha256:[0-9a-f]{64}"
)
# The result each recorded run ends with.
EXPECTED_RESULTS = {
    ("java-rest", "passed"): "passed",
    ("java-rest", "rerun"): "passed",
    ("java-rest", "edited-not-updated"): "passed",
    ("java-rest", "interrupted"): "passed",
    ("java-rest", "not-run"): "not-run",
    ("java-rest", "setup-error"): "failed",
    ("java-rest", "tree-changed"): "failed",
    ("java-rest", "vacuous"): "failed",
    ("pact-project", "blocked"): "blocked",
    ("no-examples", "draft-only"): "draft-only",
}
# Runs that print a status table.
TABLE_SCENARIOS = [
    key
    for key in EXPECTED_RESULTS
    if key[1] not in {"not-run", "blocked", "draft-only"}
]


# The statuses that each recorded status table holds.
STATUSES_BY_SCENARIO = {
    ("java-rest", "passed"): {"verified"},
    ("java-rest", "rerun"): {"verified"},
    ("java-rest", "edited-not-updated"): {"verified"},
    ("java-rest", "interrupted"): {"verified"},
    ("java-rest", "setup-error"): {"setup-error"},
    ("java-rest", "tree-changed"): {"verified"},
    ("java-rest", "vacuous"): {"vacuous", "verified"},
}


def scenarios_with(status: str) -> list[tuple[str, str]]:
    return sorted(key for key, held in STATUSES_BY_SCENARIO.items() if status in held)


def read(fixture: str, scenario: str) -> str:
    return (FIXTURES / fixture / "transcripts" / f"{scenario}.txt").read_text(
        encoding="utf-8"
    )


def last_line(text: str) -> str:
    return text.rstrip("\n").splitlines()[-1]


def status_rows(text: str) -> dict[str, dict[str, str]]:
    """The status table rows, keyed by file."""
    return {row["File"]: row for row in table_rows(text)}


def causes_with_status(fixture: str, scenario: str, status: str) -> list[str]:
    """The cause or failing-check cell of each table row that has `status`."""
    return [
        row["Cause or failing check"]
        for row in status_rows(read(fixture, scenario)).values()
        if row["Status"] == status
    ]


def porcelain_paths(text: str) -> list[str]:
    """The paths that `git status --porcelain` listed in the transcript."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if "git status --porcelain" in line)
    inline = lines[start].split("--porcelain:", 1)[1].strip()
    if inline:
        return (
            []
            if inline == "(clean)"
            else re.findall(r"(?:^|\s)[MADR?]{1,2} (\S+)", inline)
        )
    found = []
    for line in lines[start + 1 :]:
        match = re.match(r"\s+[ MADR?]{1,2} (\S+)$", line)
        if not match:
            break
        found.append(match.group(1))
    return found


def line_starting(text: str, prefix: str) -> list[str]:
    return [
        line.strip() for line in text.splitlines() if line.strip().startswith(prefix)
    ]


def test_every_recorded_scenario_has_one_transcript_and_no_transcript_is_unlisted():
    on_disk = {
        (path.parent.parent.name, path.stem)
        for path in FIXTURES.glob("*/transcripts/*.txt")
    }
    assert on_disk == set(EXPECTED_RESULTS)


@pytest.mark.parametrize(("fixture", "scenario"), sorted(EXPECTED_RESULTS))
def test_the_last_line_is_the_expected_result_line(fixture, scenario):
    text = read(fixture, scenario)
    assert last_line(text) == f"{RESULT_PREFIX}{EXPECTED_RESULTS[(fixture, scenario)]}"


@pytest.mark.parametrize(("fixture", "scenario"), sorted(EXPECTED_RESULTS))
def test_a_transcript_holds_one_result_line(fixture, scenario):
    assert len(line_starting(read(fixture, scenario), RESULT_PREFIX)) == 1


@pytest.mark.parametrize(("fixture", "scenario"), sorted(EXPECTED_RESULTS))
def test_a_transcript_names_no_host_path(fixture, scenario):
    assert not re.search(r"/Users/|/private/|/var/folders/", read(fixture, scenario))


@pytest.mark.parametrize(("fixture", "scenario"), TABLE_SCENARIOS)
def test_the_result_line_is_the_rollup_of_the_status_table(fixture, scenario):
    text = read(fixture, scenario)
    statuses = [row["Status"] for row in status_rows(text).values()]
    assert statuses
    assert set(statuses) <= TEST_STATUSES
    if line_starting(text, "hard error:"):
        statuses.append(TREE_CHANGED)
    assert last_line(text) == f"{RESULT_PREFIX}{rollup(statuses)}"


def test_the_passing_run_verifies_each_test_and_shows_each_mutation_failing_on_its_check():
    rows = status_rows(read("java-rest", "passed"))
    assert {row["Status"] for row in rows.values()} == {"verified"}
    consumer, provider = (
        rows[CONSUMER_TEST]["Cause or failing check"],
        rows[PROVIDER_TEST]["Cause or failing check"],
    )
    assert "broken request: failed on request-conforms" in consumer
    assert "skipped mock call: failed on mock-invoked" in consumer
    assert "broken response field: failed on schema-check" in provider


def test_the_passing_run_changes_only_generated_files_and_the_test_setup():
    paths = porcelain_paths(read("java-rest", "passed"))
    assert sorted(paths) == sorted([CONSUMER_TEST, PROVIDER_TEST, "pom.xml", AUDIT_LOG])


def test_the_passing_run_checks_the_tree_against_the_recorded_hashes_and_finds_no_change():
    verify = line_starting(read("java-rest", "passed"), "[7 write boundary]")
    assert len(verify) == 1
    assert verify[0].endswith("exit 0")


def test_the_rerun_leaves_every_generated_file_with_the_same_content():
    text = read("java-rest", "rerun")
    assert "generated file sha256 before == after: True" in text
    assert [line.rsplit(": ", 1)[1] for line in line_starting(text, "write:")] == [
        "own, body unchanged, not rewritten"
    ] * 2
    assert porcelain_paths(text) == [AUDIT_LOG]


def test_a_hand_edited_test_is_skipped_run_and_listed_as_edited_not_updated():
    text = read("java-rest", "edited-not-updated")
    assert (
        f"write: {CONSUMER_TEST}: edited, skipped (not rewritten)"
        in line_starting(text, "write:")[0]
    )
    assert f"Edited, not updated: {CONSUMER_TEST} (edited, not updated)" in text
    assert status_rows(text)[CONSUMER_TEST]["Status"] == "verified"
    assert porcelain_paths(text) == [AUDIT_LOG]


def test_a_failed_image_pull_is_a_setup_error_that_names_the_image_and_the_next_command():
    # The run forces the pull failure by pinning an all-zero digest, so the zeros in this
    # transcript are intended: no registry holds an image with that digest.
    text = read("java-rest", "setup-error")
    rows = status_rows(text)
    assert {row["Status"] for row in rows.values()} == {"setup-error"}
    for row in rows.values():
        cause = row["Cause or failing check"]
        assert "image pull failed for" in cause
        assert IMAGE_REFERENCE.search(cause)
    next_commands = line_starting(text, "Next (")
    assert len(next_commands) == len(rows)
    assert all(
        'docker pull "quay.io/microcks/microcks-uber:' in line for line in next_commands
    )


@pytest.mark.parametrize(("fixture", "scenario"), TABLE_SCENARIOS)
def test_every_operation_with_a_generated_test_is_covered_whatever_its_status(
    fixture, scenario
):
    text = read(fixture, scenario)
    (covered,) = line_starting(text, "- covered:")
    operations = {row["Operation"] for row in status_rows(text).values()}
    assert set(covered.removeprefix("- covered: ").split(", ")) == operations


def test_a_production_file_changed_mid_run_is_a_hard_error_that_names_the_file_and_how_to_restore_it():
    text = read("java-rest", "tree-changed")
    (error,) = line_starting(text, "hard error:")
    assert (
        error
        == f"hard error: {PRODUCTION_FILE}: changed during the run. Restore it: git checkout -- {PRODUCTION_FILE}"
    )
    assert PRODUCTION_FILE in porcelain_paths(text)


def test_a_restart_after_a_kill_during_a_mutation_reports_the_tree_unchanged():
    text = read("java-rest", "interrupted")
    assert "first run killed during a mutation" in text
    assert INTERRUPTED_CLEAN in text
    assert text.index(INTERRUPTED_CLEAN) < text.index("tree hashes recorded")


def test_a_test_that_cannot_fail_is_vacuous_and_fails_the_run():
    text = read("java-rest", "vacuous")
    rows = status_rows(text)
    weak = rows[CONSUMER_TEST]
    assert weak["Status"] == "vacuous"
    assert "broken request: passed" in weak["Cause or failing check"]
    assert "skipped mock call: passed" in weak["Cause or failing check"]
    assert rows[PROVIDER_TEST]["Status"] == "verified"


def test_the_provider_test_reaches_the_service_through_an_exposed_host_port():
    source = (FIXTURES / "java-rest" / "generated" / PROVIDER_TEST).read_text(
        encoding="utf-8"
    )
    assert "host.docker.internal" not in source
    assert "host.testcontainers.internal:" in source
    # The port must be exposed before the Microcks container starts.
    assert source.index("Testcontainers.exposeHostPorts(") < source.index(
        "microcks.start()"
    )


def test_a_stopped_container_runtime_is_a_missing_tool_that_runs_no_test():
    text = read("java-rest", "not-run")
    assert "container-runtime: missing" in text
    assert "Install: brew install --cask docker-desktop" in text
    assert "No test ran." in text


def test_a_project_that_uses_pact_is_blocked_before_anything_is_added():
    text = read("pact-project", "blocked")
    assert "Another contract tool exists: Pact" in text
    assert porcelain_paths(text) == []


def test_an_artifact_with_no_examples_gets_an_unapproved_draft_and_no_test():
    text = read("no-examples", "draft-only")
    draft = "src/test/resources/contract/widgets-examples.yaml"
    assert f"Drafts: {draft} (unapproved)" in text
    assert "wrote the drafts and no test" in text
    assert sorted(porcelain_paths(text)) == sorted([AUDIT_LOG, draft])


VERDICT = re.compile(
    r"^Verdict: (\w+)\. (\d+) tests: ([^;]+?)(?:; hard error: ([\w-]+))?\.$"
)


@pytest.mark.parametrize(("fixture", "scenario"), TABLE_SCENARIOS)
def test_the_verdict_line_counts_the_table_rows_and_names_the_result(fixture, scenario):
    text = read(fixture, scenario)
    (verdict,) = line_starting(text, "Verdict:")
    match = VERDICT.match(verdict)
    assert match, verdict
    result, total, counts, hard_error = match.groups()
    statuses = [row["Status"] for row in status_rows(text).values()]
    assert result == last_line(text).removeprefix(RESULT_PREFIX)
    assert int(total) == len(statuses)
    assert counts == ", ".join(
        f"{count} {status}" for status, count in sorted(Counter(statuses).items())
    )
    assert (hard_error is not None) == bool(line_starting(text, "hard error:"))


@pytest.mark.parametrize(("fixture", "scenario"), sorted(STATUSES_BY_SCENARIO))
def test_each_status_table_holds_the_statuses_the_run_was_recorded_with(
    fixture, scenario
):
    found = {row["Status"] for row in status_rows(read(fixture, scenario)).values()}
    assert found == STATUSES_BY_SCENARIO[(fixture, scenario)]


@pytest.mark.parametrize(("fixture", "scenario"), scenarios_with("verified"))
def test_a_verified_test_failed_every_mutation(fixture, scenario):
    causes = causes_with_status(fixture, scenario, "verified")
    assert causes
    assert [c for c in causes if ": passed" in c or "failed on" not in c] == []


@pytest.mark.parametrize(("fixture", "scenario"), scenarios_with("vacuous"))
def test_a_vacuous_test_passed_at_least_one_mutation(fixture, scenario):
    causes = causes_with_status(fixture, scenario, "vacuous")
    assert causes
    assert [c for c in causes if ": passed" not in c] == []


@pytest.mark.parametrize(("fixture", "scenario"), TABLE_SCENARIOS)
def test_the_tree_check_exits_non_zero_exactly_when_it_prints_a_hard_error(
    fixture, scenario
):
    text = read(fixture, scenario)
    (verify,) = line_starting(text, "[7 write boundary]")
    exit_code = int(verify.rsplit(" exit ", 1)[1])
    assert (exit_code != 0) == bool(line_starting(text, "hard error:"))


def test_each_hash_in_the_rerun_is_the_same_before_and_after():
    pairs = re.findall(
        r"^\s+\S+: (\w+) -> (\w+)$", read("java-rest", "rerun"), re.MULTILINE
    )
    assert len(pairs) == 2
    assert all(before == after for before, after in pairs)
