"""Unit tests for scripts/gherkin_failure_path_gate.py (issue #1420).

Covers the failure-path coverage gate: keyword matching against scenario
titles + step text, directory scanning, the main() CLI's exit-code contract,
and the accepted false-positive limitation of the keyword heuristic.
"""

from __future__ import annotations

import json
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(0, str(_REPO_ROOT / "plugins" / "dev-team" / "scripts"))

import gherkin_failure_path_gate as gate

HAPPY_ONLY = """Feature: Orders API

  Scenario: Create order succeeds
    Given a valid payload
    When the order is created
    Then the response status is 201
"""

HAPPY_AND_FAILURE = (
    HAPPY_ONLY
    + """
  Scenario: Create order fails when payload is missing required field
    Given a payload missing a required field
    When the order is created
    Then the response status is 400
"""
)

RETRY_POLICY = """Feature: Retry Policy

  Scenario: Retry succeeds and does not exceed the configured limit
    Given a retryable operation
    When it retries within the configured limit
    Then the operation eventually succeeds
"""


def test_feature_with_only_happy_path_is_flagged():
    features = gate.parse_features(HAPPY_ONLY, "orders.feature")
    findings = gate.find_missing_failure_path(features, gate.DEFAULT_KEYWORDS)
    assert len(findings) == 1
    assert findings[0]["feature_title"] == "Orders API"
    assert findings[0]["line"] == 1


def test_feature_with_a_failure_path_scenario_passes():
    features = gate.parse_features(HAPPY_AND_FAILURE, "orders.feature")
    findings = gate.find_missing_failure_path(features, gate.DEFAULT_KEYWORDS)
    assert findings == []


def test_file_with_no_feature_header_yields_no_findings_no_crash(tmp_path):
    f = tmp_path / "empty.feature"
    f.write_text("# just a comment\n")
    features = gate.parse_features(f.read_text(), f)
    assert features == []


def test_two_feature_blocks_in_one_file_evaluated_independently():
    text = HAPPY_ONLY + "\n" + HAPPY_AND_FAILURE.replace("Orders API", "Refunds API")
    features = gate.parse_features(text, "combined.feature")
    assert len(features) == 2
    findings = gate.find_missing_failure_path(features, gate.DEFAULT_KEYWORDS)
    assert len(findings) == 1
    assert findings[0]["feature_title"] == "Orders API"


def test_tag_on_a_following_feature_block_does_not_leak_into_this_blocks_text(tmp_path):
    """Regression test (domain-review): a Feature-level @tag on a *second*
    Feature block used to be absorbed into the first block's scenario_text
    (end_index pointed straight at the next header with no backup), so a
    keyword-matching tag like "@error-handling" on Feature B could make
    Feature A pass the gate even though Feature A has no failure-path
    scenario of its own."""
    text = (
        HAPPY_ONLY
        + "\n@error-handling\n"
        + HAPPY_ONLY.replace("Orders API", "Refunds API")
    )
    features = gate.parse_features(text, "combined.feature")
    assert len(features) == 2
    assert "error-handling" not in features[0]["scenario_text"].lower()
    findings = gate.find_missing_failure_path(features, gate.DEFAULT_KEYWORDS)
    assert {f["feature_title"] for f in findings} == {"Orders API", "Refunds API"}


def test_retry_scenario_with_no_default_keyword_substring_is_correctly_flagged():
    """The default keyword list has no substring in common with "does not
    exceed the configured limit" ("exceeds" != "exceed"), so this
    happy-path-only Feature is correctly flagged as missing a failure path.

    "exceeds" is the intended default per issue #1420; the false positive
    this test's sibling below demonstrates (via --extra-keyword "exceed")
    is an accepted, deliberately-illustrated heuristic limitation, not a
    gap in what was decided.
    """
    features = gate.parse_features(RETRY_POLICY, "retry.feature")
    findings = gate.find_missing_failure_path(features, gate.DEFAULT_KEYWORDS)
    assert len(findings) == 1


def test_extra_keyword_can_produce_a_documented_false_positive():
    """The keyword heuristic's accepted limitation, demonstrated: adding
    "exceed" via --extra-keyword makes this happy-path-only scenario pass
    the gate, because "exceed" happens to be a substring of its text — even
    though it has no real failure path. This is the documented heuristic
    limitation (module docstring, issue #1420), not correct classification.
    """
    features = gate.parse_features(RETRY_POLICY, "retry.feature")
    keywords = list(gate.DEFAULT_KEYWORDS) + ["exceed"]
    findings = gate.find_missing_failure_path(features, keywords)
    assert findings == []  # false positive: no real failure-path scenario exists


def test_keyword_override_replaces_default_list_entirely():
    """Unit-level check of find_missing_failure_path's own contract: passing
    ["succeeds"] as the keyword list means only "succeeds" is checked —
    none of DEFAULT_KEYWORDS apply. A happy-path-only feature whose text
    happens to contain "succeeds" is therefore (incorrectly, but as
    designed for this deliberately simple heuristic) treated as having a
    failure path — proving the caller's keyword list is used as-is, not
    unioned with the defaults. The --keyword flag's replace-vs-extend
    wiring through main()'s actual argparse is exercised separately by
    test_main_keyword_flag_replaces_defaults_through_cli below."""
    features = [
        {
            "file": "x",
            "line": 1,
            "feature_title": "X",
            "scenario_titles": ["Create order succeeds"],
            "scenario_text": HAPPY_ONLY,
        }
    ]
    findings = gate.find_missing_failure_path(features, ["succeeds"])
    assert findings == []


def test_main_keyword_flag_replaces_defaults_through_cli(tmp_path, capsys):
    """main()-level test for --keyword: a scenario whose only failure
    signal is a default keyword ("invalid") must still be flagged once
    --keyword discards the defaults in favor of an unrelated term."""
    (tmp_path / "orders.feature").write_text(
        "Feature: Orders API\n\n"
        "  Scenario: Create order fails when invalid\n"
        "    Given an invalid payload\n"
        "    Then the response status is 400\n"
    )
    exit_code = gate.main(["--dir", str(tmp_path), "--keyword", "unrelated-term"])
    assert exit_code == 1
    assert "Orders API" in capsys.readouterr().out


def test_main_json_output_contract(tmp_path, capsys):
    (tmp_path / "orders.feature").write_text(HAPPY_ONLY)
    exit_code = gate.main(["--dir", str(tmp_path), "--json"])
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"scanned", "findings"}
    assert payload["scanned"] == [str(tmp_path / "orders.feature")]
    assert payload["findings"][0]["feature_title"] == "Orders API"
    assert payload["findings"][0]["file"] == str(tmp_path / "orders.feature")
    assert payload["findings"][0]["line"] == 1


def test_main_exits_zero_when_all_features_have_failure_path(tmp_path, capsys):
    (tmp_path / "orders.feature").write_text(HAPPY_AND_FAILURE)
    exit_code = gate.main(["--dir", str(tmp_path)])
    assert exit_code == 0
    assert "OK" in capsys.readouterr().out


def test_main_names_file_and_line_for_findings(tmp_path, capsys):
    (tmp_path / "orders.feature").write_text(HAPPY_ONLY)
    exit_code = gate.main(["--dir", str(tmp_path)])
    assert exit_code == 1
    out = capsys.readouterr().out
    assert "orders.feature:1" in out
    assert "Orders API" in out


def test_main_does_not_silently_pass_when_dir_does_not_exist(tmp_path, capsys):
    """Regression test (correctness-review): a nonexistent --dir used to
    silently scan zero files and print an affirmative "OK" — an all-clear
    for zero evidence. It must now warn and exit non-zero instead."""
    missing_dir = tmp_path / "does-not-exist"
    exit_code = gate.main(["--dir", str(missing_dir)])
    assert exit_code == 2
    out = capsys.readouterr().out
    # A bare "OK" substring check is a false-positive trap: tmp_path embeds
    # the pytest-generated "pytest-of-<OS username>" segment, which can
    # itself contain the substring "OK" depending on the account name. The
    # success path only ever emits a line starting with "OK:" — check for
    # that instead.
    assert not any(line.startswith("OK:") for line in out.splitlines())
    assert "no .feature files found" in out


def test_main_json_warns_when_dir_does_not_exist(tmp_path, capsys):
    missing_dir = tmp_path / "does-not-exist"
    exit_code = gate.main(["--dir", str(missing_dir), "--json"])
    assert exit_code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["scanned"] == []
    assert payload["findings"] == []
    assert "no .feature files found" in payload["warning"]


@pytest.mark.skipif(
    sys.platform.startswith("win"),
    reason="NTFS rejects raw control-byte filenames; POSIX-only fixture",
)
def test_main_strips_control_characters_from_file_path_in_text_output(tmp_path, capsys):
    """Security regression (issue #1526 review): the scanned file's path is
    drawn from the same untrusted repository as the Feature title printed
    right next to it, and must get the same CWE-150 terminal-escape guard —
    a crafted filename must not bypass it."""
    hostile_name = "orders\x1b[31m.feature"
    (tmp_path / hostile_name).write_text(HAPPY_ONLY)
    exit_code = gate.main(["--dir", str(tmp_path)])
    assert exit_code == 1
    out = capsys.readouterr().out
    assert "\x1b" not in out


def test_main_strips_control_characters_from_feature_title_in_text_output(
    tmp_path, capsys
):
    """The Feature: title guard is a separate _safe_for_terminal call site
    from the file-path guard above — each needs its own hostile-input
    coverage, or reverting just this one call would leave the suite green."""
    hostile = """Feature: Orders API\x1b[31m

  Scenario: Create order succeeds
    Given a valid payload
    When the order is created
    Then the response status is 201
"""
    (tmp_path / "orders.feature").write_text(hostile)
    exit_code = gate.main(["--dir", str(tmp_path)])
    assert exit_code == 1
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "Orders API" in out


def test_main_strips_control_characters_from_dirs_display_when_dir_is_missing(
    tmp_path, capsys
):
    """--dir is composed by gherkin-derive from a probe of the target repo,
    not always typed by a human — the WARN branch's dirs_display needs the
    same guard as a scanned file's path, since it's the same untrusted-path
    class."""
    hostile_dir = tmp_path / "nope\x1b[31m"
    exit_code = gate.main(["--dir", str(hostile_dir)])
    assert exit_code == 2
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "no .feature files found" in out
