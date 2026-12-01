"""Consistency of the recorded hook `if` filter evidence with the code it came
from.

`docs/spikes/hook-if-filter.json` is the output of a paid live probe. These
tests pin that it still describes today's code without re-running the probe:

  1. Its corpus hash is the current corpus's.
  2. Its candidates are the probe's, and its rows are the corpus commands.
  3. Today's detectors act on the same commands the probe recorded.
  4. Each stored verdict, older-release status, and plain `ls` result follows
     from the rows the probe recorded.

Which registrations those verdicts permit is checked in
`test_plugin_hooks_json.py`.
"""

from __future__ import annotations

import json
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import probe_hook_if as probe

from tests.hooks import command_corpus

FILTER_EVIDENCE_JSON = REPO_ROOT / "docs" / "spikes" / "hook-if-filter.json"


def _load_evidence() -> dict:
    return json.loads(FILTER_EVIDENCE_JSON.read_text(encoding="utf-8"))


def _candidate_evidence(candidate: probe.Candidate) -> dict:
    return _load_evidence()["candidates"][candidate.name]


def test_filter_evidence_matches_the_current_corpus() -> None:
    assert _load_evidence()["corpus_hash"] == command_corpus.corpus_hash(), (
        "tests/hooks/command_corpus.py changed after the filter evidence was "
        "recorded; re-run `python3 scripts/probe_hook_if.py --live` and apply "
        "its verdicts"
    )


def test_evidence_candidates_are_the_probes_candidates() -> None:
    recorded = {
        name: (candidate["pattern"], tuple(candidate["hooks"]))
        for name, candidate in _load_evidence()["candidates"].items()
    }
    assert recorded == {c.name: (c.pattern, c.hooks) for c in probe.CANDIDATES}


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_evidence_rows_are_the_current_corpus_commands(candidate) -> None:
    recorded = [row["command"] for row in _candidate_evidence(candidate)["cases"]]
    assert sorted(recorded) == sorted(command_corpus.corpus()[candidate.name]), (
        f"{candidate.name}: evidence rows differ from the corpus; re-probe"
    )


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_recorded_acts_on_matches_the_current_detector(candidate) -> None:
    drifted = [
        row["command"]
        for row in _candidate_evidence(candidate)["cases"]
        if row["acts_on"] != bool(candidate.detector(row["command"]))
    ]
    assert not drifted, (
        f"{candidate.name}: the detector changed its answer since the probe ran; "
        f"re-probe: {drifted}"
    )


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_stored_verdict_follows_from_the_recorded_rows(candidate) -> None:
    evidence = _candidate_evidence(candidate)
    stored = {"filter": evidence["filter"], "reasons": evidence["reasons"]}
    assert stored == probe.verdict(evidence["cases"], evidence["older_release_status"])


def _status_on_older_release(candidate: probe.Candidate) -> str:
    """The candidate's status as the recorded older-release run implies it."""
    older = _load_evidence()["older_release"]
    if "unverified" in older:
        return probe.UNVERIFIED
    graded = {
        case["command"]: probe.Graded(
            case["exercised"], frozenset(case["markers_started"])
        )
        for case in older["cases"]
    }
    return probe.older_status(candidate, graded)


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_stored_older_release_status_follows_from_its_run(candidate) -> None:
    stored = _candidate_evidence(candidate)["older_release_status"]
    assert stored == _status_on_older_release(candidate)


def test_stored_ls_result_follows_from_the_recorded_markers() -> None:
    markers = _load_evidence()["ls"]["markers"]
    observations = [
        probe.Observation(str(index), probe.LS, frozenset(started))
        for index, started in enumerate(markers["markers_per_observation"])
    ]
    assert markers["passed"] == probe.check_plain_ls_markers(observations)["passed"]
