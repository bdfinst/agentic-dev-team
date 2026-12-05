"""Provenance and labels of the three plan-review-acceptance eval entries.

Each entry records where its bounds came from and which contract section names
each expected finding. The clean-username fixture is labelled with what the real
critic returns on it: needs-revision with three blockers.
"""

from __future__ import annotations

import json
import re
import sys

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_graders.finding_ids import grade_finding_ids

AGENT = "plan-review-acceptance"
STEMS = [
    "pra-clean-username-rules",
    "pra-weasel-criteria",
    "pra-falsifier-gaps",
]
CALIBRATION_SOURCES = {"measured", "estimated-by-analogy"}
NOTE_PATTERN = re.compile(
    r"^Contract: (?P<path>\S+\.md) § (?P<section>[^.]+)\. Flagged: (?P<flagged>[^.]+)\."
)
CLEAN_STEM = "pra-clean-username-rules"
CLEAN_FINDING_IDS = [
    "length-charset-precedence",
    "taken-vs-invalid-precedence",
    "malformed-username-no-criterion",
]
CRITIC_PHRASINGS = {
    "length-charset-precedence": "The two criteria overlap and nothing sets precedence",
    "taken-vs-invalid-precedence": "'Matches' is undefined: an invalid name held by a legacy account has no rule",
    "malformed-username-no-criterion": "no error-path criterion for a missing, null, or non-string username",
}


def _entry(stem: str) -> dict:
    path = REPO_ROOT / "evals" / "expected" / f"{stem}.json"
    return json.loads(path.read_text())["agents"][AGENT]


def _actual(finding_ids: list[str]) -> dict:
    return {
        "verdict": "needs-revision",
        "criteria_issues": [
            {"severity": "blocker", "issue": CRITIC_PHRASINGS[fid]}
            for fid in finding_ids
        ],
        "scenario_issues": [],
        "missing_scenarios": [],
        "step_issues": [],
    }


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_source_is_a_recognised_provenance(stem):
    assert _entry(stem)["_calibration"]["source"] in CALIBRATION_SOURCES


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_note_cites_contract_section_and_flagged_ids(stem):
    entry = _entry(stem)
    match = NOTE_PATTERN.match(entry["_calibration"]["note"])
    assert match, entry["_calibration"]["note"]
    flagged = [part.strip() for part in match["flagged"].split(";")]
    assert flagged
    assert flagged == [expected["id"] for expected in entry["expectedFindingIds"]]


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_note_names_an_existing_contract(stem):
    match = NOTE_PATTERN.match(_entry(stem)["_calibration"]["note"])
    assert match
    assert (REPO_ROOT / match["path"]).is_file()


def test_clean_username_fixture_is_labelled_needs_revision():
    entry = _entry(CLEAN_STEM)
    assert entry["expectedStatus"] == "needs-revision"
    assert "clean" not in entry
    assert entry.get("maxBySeverity", {}).get("blocker") != 0
    assert [
        expected["id"] for expected in entry["expectedFindingIds"]
    ] == CLEAN_FINDING_IDS


def test_clean_username_label_passes_the_critic_output_it_was_derived_from():
    assert grade_finding_ids(_entry(CLEAN_STEM), _actual(CLEAN_FINDING_IDS)) == []


@pytest.mark.parametrize("missing", CLEAN_FINDING_IDS)
def test_clean_username_label_fails_when_one_flagged_finding_is_absent(missing):
    present = [fid for fid in CLEAN_FINDING_IDS if fid != missing]
    fails = grade_finding_ids(_entry(CLEAN_STEM), _actual(present))
    assert len(fails) == 1
    assert missing in fails[0]
