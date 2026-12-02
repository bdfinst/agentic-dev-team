"""ship_resume_guard: every verdict branch, exercised on synthetic state."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ship_resume_guard as g


def pr(n, state, head="x", body="", cross=False):
    return {"number": n, "state": state, "headRefName": head, "body": body,
            "isCrossRepository": cross}


OPEN = {1: "OPEN"}


def test_solo_merged_pr_is_shipped():
    v = g.verdict(1, OPEN, [pr(9, "MERGED", body="Closes #1")], False)
    assert (v["verdict"], v["pr"]) == ("shipped", 9)


def test_solo_closed_issue_is_shipped():
    assert g.verdict(1, {1: "CLOSED"}, [], False)["verdict"] == "shipped"


def test_solo_open_pr_monitors():
    assert g.verdict(1, OPEN, [pr(9, "OPEN", head="issue-1")], False)["verdict"] == "monitor"


def test_passing_mention_is_not_a_signal():
    v = g.verdict(1, OPEN, [pr(9, "OPEN", body="see #1 for context")], False)
    assert v["verdict"] == "first-run"


def test_artifacts_without_pr_resume():
    assert g.verdict(1, OPEN, [], True)["verdict"] == "resume"


def test_nothing_is_first_run():
    assert g.verdict(1, OPEN, [], False)["verdict"] == "first-run"


def test_parse_issue_rejects_non_numeric():
    with pytest.raises(ValueError):
        g.parse_issue("1;rm")
    assert g.parse_issue(" 3 ") == 3
