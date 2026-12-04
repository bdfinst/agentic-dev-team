"""Tests for skills/refine-spec/scripts/recheck.py.

Covers the final check before rendering: every accepted finding in
validated.json is re-verified against the source texts, so an edit made after
validation cannot put an unverified finding in the report.
"""

from __future__ import annotations

import copy
import json
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import recheck
import validate_findings as vf
import workdir
from workdir import WorkDirError

ORDERS = "Orders ship within 2 days of payment"


def _finding(finding_id: str, **overrides) -> dict:
    finding = {
        "id": finding_id,
        "raised_by": ["plan-review-acceptance"],
        "category": "gap",
        "issue": "The delivery window is not defined",
        "citations": [{"source": "S1", "quote": "within 2 days"}],
        "consequence": "Support answers disputes inconsistently",
        "alternative": {"text": "calendar days", "ruled_out_by": None},
        "classification": {
            "class": "requires-stakeholder-input",
            "question": "Which days count?",
            "recommended_answer": "Business days",
        },
        "suggested_rewrite": {
            "source": "S1",
            "target": "within 2 days",
            "action": "replace",
            "text": "within 2 business days",
        },
    }
    finding.update(overrides)
    return {key: value for key, value in finding.items() if value is not ...}


def _validated(*accepted: dict, rejected: list | None = None) -> dict:
    return {
        "accepted": list(accepted),
        "rejected": rejected or [],
        "panel": {},
        "triggers": {},
    }


def _recheck(validated: dict, orders: str = ORDERS) -> recheck.Rechecked:
    return recheck.recheck(validated, {"S1": orders})


def test_findings_that_still_verify_pass_through_unchanged():
    validated = _validated(_finding("F1"), _finding("F2", issue="Second"))

    result = _recheck(copy.deepcopy(validated))

    assert result.accepted == validated["accepted"]
    assert result.rejected == []


def test_a_finding_edited_after_validation_moves_to_rejected_and_the_rest_stay():
    edited = _finding("F1", citations=[{"source": "S1", "quote": "within 48 hours"}])
    untouched = _finding("F2")

    result = _recheck(_validated(edited, untouched))

    assert result.accepted == [untouched]
    assert result.rejected == [
        {
            "raised_by": ["plan-review-acceptance"],
            "reason": "citation not found in S1",
            "issue": "The delivery window is not defined",
            "quotes": ["within 48 hours"],
        }
    ]


def test_a_rewrite_edited_after_validation_is_re_checked():
    edited = _finding(
        "F1",
        suggested_rewrite={
            "source": "S1",
            "target": "within 9 days",
            "action": "replace",
            "text": "x",
        },
    )

    result = _recheck(_validated(edited))

    assert [r["reason"] for r in result.rejected] == ["rewrite target not found in S1"]


def test_a_field_removed_after_validation_is_re_checked():
    result = _recheck(_validated(_finding("F1", consequence=...)))

    assert [r["reason"] for r in result.rejected] == ["missing consequence"]


def test_an_inferable_class_set_after_validation_without_proof_is_downgraded_again():
    forged = _finding(
        "F1",
        classification={
            "class": "inferable",
            "resolution": "calendar days",
            "rationale": "Obvious",
        },
    )

    result = _recheck(_validated(forged))

    (accepted,) = result.accepted
    assert accepted["classification"]["class"] == "requires-stakeholder-input"
    assert accepted["classification"]["recommended_answer"] == "calendar days"


def test_a_source_text_changed_after_validation_rejects_the_finding():
    result = _recheck(_validated(_finding("F1")), orders="Orders ship promptly")

    assert [r["reason"] for r in result.rejected] == ["citation not found in S1"]


def test_earlier_rejections_are_kept_and_listed_before_new_ones():
    earlier = {
        "raised_by": ["plan-review-ux"],
        "reason": "empty citation",
        "issue": "Earlier",
        "quotes": [" "],
    }
    broken = _finding("F1", citations=[{"source": "S9", "quote": "x"}])

    result = _recheck(_validated(broken, rejected=[earlier]))

    assert [r["issue"] for r in result.rejected] == [
        "Earlier",
        "The delivery window is not defined",
    ]
    assert result.rejected[0] == earlier


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"id": ...}, "invalid id"),
        ({"id": "G1"}, "invalid id"),
        ({"id": "F0"}, "invalid id"),
        ({"id": "F" + "1" * 10}, "invalid id"),
        ({"id": "F1\n"}, "invalid id"),
        ({"id": 1}, "invalid id"),
        ({"raised_by": ...}, "missing raised_by"),
        ({"raised_by": []}, "missing raised_by"),
        ({"raised_by": "plan-review-ux"}, "missing raised_by"),
    ],
)
def test_a_finding_without_a_usable_id_or_raiser_is_rejected(overrides, reason):
    result = _recheck(_validated(_finding("F1", **overrides)))

    assert result.accepted == []
    assert [r["reason"] for r in result.rejected] == [reason]


def test_a_repeated_id_is_rejected_after_its_first_use():
    result = _recheck(_validated(_finding("F1"), _finding("F1", issue="Again")))

    assert [f["issue"] for f in result.accepted] == [
        "The delivery window is not defined"
    ]
    assert [r["reason"] for r in result.rejected] == ["duplicate id F1"]


def test_notes_that_are_not_a_list_of_text_are_dropped():
    result = _recheck(_validated(_finding("F1", notes="oops")))

    assert "notes" not in result.accepted[0]


def test_a_rejected_entry_with_the_wrong_shape_is_kept_in_a_usable_form():
    result = _recheck(_validated(rejected=["junk", {"reason": 3, "quotes": "q"}]))

    assert result.rejected == [
        {
            "raised_by": [],
            "reason": "malformed rejected entry",
            "issue": "",
            "quotes": [],
        },
        {
            "raised_by": [],
            "reason": "malformed rejected entry",
            "issue": "",
            "quotes": [],
        },
    ]


@pytest.mark.parametrize("key", ["accepted", "rejected"])
def test_a_validated_file_whose_findings_are_not_a_list_is_an_error(key):
    validated = _validated()
    validated[key] = "no"

    with pytest.raises(TypeError) as excinfo:
        recheck.recheck(validated, {"S1": ORDERS})

    assert str(excinfo.value) == f"{key} must be a JSON list"


def test_work_dir_names_the_file_when_a_findings_list_is_not_a_list(tmp_path):
    _write_work_dir(tmp_path)
    workdir.write_json(tmp_path, "validated.json", {"accepted": "no", "rejected": []})

    with pytest.raises(WorkDirError) as excinfo:
        recheck.recheck_work_dir(tmp_path)

    assert str(excinfo.value) == (
        f"validated.json in work directory {tmp_path}: accepted must be a JSON list"
    )


def _write_work_dir(tmp_path, text: str = ORDERS) -> None:
    manifest = {
        "slug_hint": "export",
        "rerun": "/refine-spec specs/export.md",
        "sources": [
            {
                "id": "S1",
                "kind": "file",
                "label": "specs/export.md",
                "text_path": "sources/S1.txt",
                "load": "none",
            }
        ],
    }
    workdir.write_sources(tmp_path, manifest, {"S1": text})


def test_work_dir_round_trip_edits_in_validated_json_are_caught(tmp_path):
    _write_work_dir(tmp_path)
    panel = tmp_path / "panel"
    panel.mkdir()
    findings = [
        {k: v for k, v in _finding("x").items() if k not in ("id", "raised_by")},
        {
            k: v
            for k, v in _finding("x", issue="Second").items()
            if k not in ("id", "raised_by")
        },
    ]
    (panel / "plan-review-acceptance.out").write_text(
        json.dumps({"findings": findings}), encoding="utf-8"
    )
    vf.validate(tmp_path)
    validated = workdir.load_json(tmp_path, "validated.json")
    validated["accepted"][0]["citations"][0]["quote"] = "within 48 hours"
    workdir.write_json(tmp_path, "validated.json", validated)

    result = recheck.recheck_work_dir(tmp_path)

    assert [f["id"] for f in result.accepted] == ["F2"]
    assert [r["reason"] for r in result.rejected] == ["citation not found in S1"]


def test_work_dir_with_a_malformed_validated_file_names_the_file(tmp_path):
    _write_work_dir(tmp_path)
    (tmp_path / "validated.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(WorkDirError) as excinfo:
        recheck.recheck_work_dir(tmp_path)

    assert str(excinfo.value) == (
        f"validated.json in work directory {tmp_path}: not valid JSON"
    )
