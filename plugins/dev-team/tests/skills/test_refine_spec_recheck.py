"""Tests for skills/refine-spec/scripts/recheck.py.

Covers the final check before rendering: every accepted finding in
validated.json is re-verified against the source texts, so an edit made after
validation cannot put an unverified finding in the report.
"""

from __future__ import annotations

import copy
import json
import sys
from types import SimpleNamespace

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import finding_schema as fs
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


# --- merges ------------------------------------------------------------------

ACCEPTANCE = "plan-review-acceptance"
STRATEGIC = "plan-review-strategic"
DESIGN = "plan-review-design"


def _ambiguity(finding_id: str, panelist: str, *quotes: str, inferable=False):
    classification = (
        {"class": "inferable", "resolution": "Use UTC", "rationale": "Stated"}
        if inferable
        else {
            "class": "requires-stakeholder-input",
            "question": f"Question {finding_id}?",
            "recommended_answer": f"Answer {finding_id}",
        }
    )
    return _finding(
        finding_id,
        category="ambiguity",
        raised_by=[panelist],
        issue=f"Issue {finding_id}",
        citations=[{"source": "S1", "quote": quote} for quote in quotes],
        alternative={"text": "no plausible alternative", "ruled_out_by": None},
        classification=classification,
        suggested_rewrite={
            "source": "S1",
            "target": quotes[0],
            "action": "replace",
            "text": f"Rewrite {finding_id}",
        },
    )


def _merge(*ids: str) -> dict:
    return {"merged_from": list(ids)}


def _separate(*ids: str, reason: str = "different problems") -> dict:
    return {"findings": list(ids), "reason": reason}


def _merged(validated: dict, merges: dict | None, orders: str = ORDERS):
    return recheck.recheck(validated, {"S1": orders}, merges)


def _overlapping_pair() -> dict:
    return _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days", inferable=True),
        _ambiguity("F2", STRATEGIC, "ship within 2"),
    )


def test_a_merge_keeps_the_strictest_findings_content_and_every_citation_and_raiser():
    result = _merged(_overlapping_pair(), {"merges": [_merge("F1", "F2")]})

    (merged,) = result.accepted
    assert merged["id"] == "F2"
    assert merged["classification"]["question"] == "Question F2?"
    assert merged["issue"] == "Issue F2"
    assert merged["suggested_rewrite"]["text"] == "Rewrite F2"
    assert [c["quote"] for c in merged["citations"]] == [
        "within 2 days",
        "ship within 2",
    ]
    assert merged["raised_by"] == [ACCEPTANCE, STRATEGIC]
    assert result.rejected == []
    assert set(result.spans) == {"F2"}
    assert len(result.spans["F2"]) == 2


def test_a_stakeholder_finding_outranks_an_inferable_one_whatever_their_ids():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days"),
        _ambiguity("F2", STRATEGIC, "ship within 2", inferable=True),
    )

    (merged,) = _merged(validated, {"merges": [_merge("F1", "F2")]}).accepted

    assert merged["id"] == "F1"
    assert merged["classification"]["class"] == "requires-stakeholder-input"


def test_equally_strict_findings_go_to_the_lowest_id_by_number():
    validated = _validated(
        _ambiguity("F10", ACCEPTANCE, "within 2 days"),
        _ambiguity("F9", STRATEGIC, "ship within 2"),
    )

    (merged,) = _merged(validated, {"merges": [_merge("F10", "F9")]}).accepted

    assert merged["id"] == "F9"


def test_an_inferable_primary_keeps_its_own_content_when_every_finding_is_inferable():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days", inferable=True),
        _ambiguity("F2", STRATEGIC, "ship within 2", inferable=True),
    )

    (merged,) = _merged(validated, {"merges": [_merge("F2", "F1")]}).accepted

    assert merged["id"] == "F1"
    assert merged["classification"]["class"] == "inferable"


def test_a_citation_repeated_in_the_same_source_is_kept_once():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days"),
        _ambiguity("F2", STRATEGIC, "within  2 days", "ship within 2"),
    )

    (merged,) = _merged(validated, {"merges": [_merge("F1", "F2")]}).accepted

    assert [c["quote"] for c in merged["citations"]] == [
        "within 2 days",
        "ship within 2",
    ]


def test_the_same_text_cited_from_two_sources_is_kept_twice():
    first = _ambiguity("F1", ACCEPTANCE, "within 2 days")
    first["citations"].append({"source": "S2", "quote": "within 2 days"})
    validated = _validated(first, _ambiguity("F2", STRATEGIC, "ship within 2"))

    result = recheck.recheck(
        validated,
        {"S1": ORDERS, "S2": "Orders ship within 2 days"},
        {"merges": [_merge("F1", "F2")]},
    )

    (merged,) = result.accepted
    assert [(c["source"], c["quote"]) for c in merged["citations"]] == [
        ("S1", "within 2 days"),
        ("S2", "within 2 days"),
        ("S1", "ship within 2"),
    ]


def test_a_merge_of_three_findings_in_one_group_combines_all_three():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "Orders ship within"),
        _ambiguity("F2", STRATEGIC, "of payment"),
        _ambiguity("F3", DESIGN, "ship within 2 days of"),
    )

    result = _merged(validated, {"merges": [_merge("F1", "F2", "F3")]})

    (merged,) = result.accepted
    assert merged["raised_by"] == [ACCEPTANCE, STRATEGIC, DESIGN]
    assert len(merged["citations"]) == 3


def _lone_finding_validated() -> dict:
    validated = _overlapping_pair()
    validated["accepted"].append(
        _finding(
            "F3",
            category="gap",
            raised_by=[DESIGN],
            citations=[{"source": "S1", "quote": "of payment"}],
        )
    )
    return validated


@pytest.mark.parametrize(
    ("merged_from", "reason"),
    [
        (["F1", "F3"], "merge spans overlap groups"),
        ([], "merge has fewer than two findings"),
        (["F1"], "merge has fewer than two findings"),
        (["F1", "F1"], "merge has fewer than two findings"),
        (["F1", "F9"], "merge names unknown finding F9"),
        (["F3", "F9"], "merge names unknown finding F9"),
    ],
)
def test_a_merge_that_breaks_provenance_is_rejected_and_every_finding_stays(
    merged_from, reason
):
    result = _merged(
        _lone_finding_validated(), {"merges": [{"merged_from": merged_from}]}
    )

    assert [f["id"] for f in result.accepted] == ["F1", "F2", "F3"]
    assert [r["reason"] for r in result.rejected] == [reason]


def test_a_rejected_merge_entry_names_the_findings_it_tried_to_join():
    result = _merged(_lone_finding_validated(), {"merges": [_merge("F1", "F3")]})

    assert result.rejected == [
        {
            "raised_by": [],
            "reason": "merge spans overlap groups",
            "issue": "Merge of F1, F3",
            "quotes": [],
        }
    ]


def test_two_findings_in_no_group_cannot_be_merged():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days"),
        _ambiguity("F2", STRATEGIC, "of payment"),
    )

    result = _merged(validated, {"merges": [_merge("F1", "F2")]})

    assert [r["reason"] for r in result.rejected] == ["merge spans overlap groups"]
    assert len(result.accepted) == 2


def test_the_overlap_groups_in_validated_json_are_not_trusted():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days"),
        _ambiguity("F2", STRATEGIC, "of payment"),
    )
    validated["overlap_groups"] = [["F1", "F2"]]

    result = _merged(validated, {"merges": [_merge("F1", "F2")]})

    assert [r["reason"] for r in result.rejected] == ["merge spans overlap groups"]


def test_a_finding_merged_away_cannot_be_named_again():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "Orders ship within"),
        _ambiguity("F2", STRATEGIC, "of payment"),
        _ambiguity("F3", DESIGN, "ship within 2 days of"),
    )

    result = _merged(validated, {"merges": [_merge("F1", "F3"), _merge("F3", "F2")]})

    assert [r["reason"] for r in result.rejected] == ["merge names unknown finding F3"]
    assert [f["id"] for f in result.accepted] == ["F1", "F2"]


@pytest.mark.parametrize(
    "entry",
    [
        None,
        "F1 and F2",
        ["F1", "F2"],
        {},
        {"merged_from": "F1"},
        {"merged_from": [1, 2]},
    ],
)
def test_a_malformed_merge_entry_is_rejected_not_raised(entry):
    result = _merged(_overlapping_pair(), {"merges": [entry]})

    assert [r["reason"] for r in result.rejected] == ["malformed merge"]
    assert len(result.accepted) == 2


@pytest.mark.parametrize(
    ("merges", "undecided"),
    [
        ({"merges": [_merge("F1", "F2")]}, 0),
        ({"kept_separate": [_separate("F1", "F2")]}, 0),
        ({"kept_separate": [_separate("F1", "F2", reason="")]}, 1),
        ({"kept_separate": [_separate("F1", "F2", reason="  ")]}, 1),
        ({"kept_separate": [{"findings": ["F1", "F2"]}]}, 1),
        ({"kept_separate": [_separate("F1", "F9")]}, 1),
        ({"kept_separate": [_separate("F1")]}, 1),
        ({"kept_separate": ["F1 and F2", None]}, 1),
        ({"merges": [_merge("F1", "F9")]}, 1),
        ({}, 1),
        (None, 1),
    ],
)
def test_a_group_with_no_decision_is_counted(merges, undecided):
    result = _merged(_overlapping_pair(), merges)

    assert result.undecided_groups == undecided


def test_each_group_needs_its_own_decision():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days"),
        _ambiguity("F2", STRATEGIC, "ship within 2"),
        _finding(
            "F3",
            raised_by=[ACCEPTANCE],
            citations=[{"source": "S1", "quote": "Orders"}],
        ),
        _finding(
            "F4", raised_by=[STRATEGIC], citations=[{"source": "S1", "quote": "Orders"}]
        ),
    )

    result = _merged(validated, {"merges": [_merge("F1", "F2")]})

    assert result.undecided_groups == 1


def test_findings_that_overlap_nothing_need_no_decision():
    validated = _validated(
        _ambiguity("F1", ACCEPTANCE, "within 2 days"),
        _ambiguity("F2", STRATEGIC, "of payment"),
    )

    assert _merged(validated, None).undecided_groups == 0


IDS_PY = "def new_id():\n    return uuid4().hex\n"


def _repo_finding(finding_id: str, quote: str, panelist: str) -> dict:
    return _ambiguity(finding_id, panelist, quote) | {
        "citations": [{"path": "src/ids.py", "line": 2, "quote": quote}],
        "suggested_rewrite": {
            "source": "S1",
            "target": "within 2 days",
            "action": "replace",
            "text": "Rewrite",
        },
    }


def _ids_reader(path):
    return SimpleNamespace(text=IDS_PY, error=None)


def test_a_repo_citation_both_findings_hold_is_kept_once_in_a_merge():
    validated = _validated(
        _repo_finding("F1", "return uuid4().hex", ACCEPTANCE),
        _repo_finding("F2", "return  uuid4().hex", STRATEGIC),
    )

    result = recheck.recheck(
        validated, {"S1": ORDERS}, {"merges": [_merge("F1", "F2")]}, _ids_reader
    )

    assert result.undecided_groups == 0
    assert [f["citations"] for f in result.accepted] == [
        [{"path": "src/ids.py", "line": 2, "quote": "return uuid4().hex"}]
    ]


def test_a_merge_whose_result_fails_the_re_check_leaves_the_findings_in_place():
    calls = []

    def reader_that_vouches_twice(path):
        calls.append(path)
        if len(calls) <= 2:
            return _ids_reader(path)
        return SimpleNamespace(text=None, error="repo file not found: " + path)

    validated = _validated(
        _repo_finding("F1", "return uuid4().hex", ACCEPTANCE),
        _repo_finding("F2", "uuid4().hex", STRATEGIC),
    )

    result = recheck.recheck(
        validated,
        {"S1": ORDERS},
        {"merges": [_merge("F1", "F2")]},
        reader_that_vouches_twice,
    )

    assert [f["id"] for f in result.accepted] == ["F1", "F2"]
    assert [r["reason"] for r in result.rejected] == ["repo file not found: src/ids.py"]
    assert result.undecided_groups == 1


# --- completions of adapted gherkin findings -----------------------------------

CRITIC_1 = "gherkin-quality-critic-1"
CRITIC_2 = "gherkin-quality-critic-2"
FEATURE = "Scenario: Transfer succeeds"


def _awaiting(finding_id: str, panelist: str = CRITIC_1, title="Transfer succeeds"):
    return {
        "id": finding_id,
        "raised_by": [panelist],
        "category": "gap",
        "citations": [{"source": "S1", "quote": title}],
        "needs_completion": True,
        **fs.empty_content(),
    }


def _content(**overrides) -> dict:
    content = {
        "issue": "No scenario covers a failed transfer",
        "consequence": "Overdrafts ship untested",
        "alternative": {"text": "reject silently", "ruled_out_by": None},
        "classification": {
            "class": "requires-stakeholder-input",
            "question": "What happens on insufficient funds?",
            "recommended_answer": "Reject with an error",
        },
        "suggested_rewrite": {
            "source": "S1",
            "target": "Transfer succeeds",
            "action": "insert-after",
            "text": " and Transfer fails",
        },
    }
    content.update(overrides)
    return {key: value for key, value in content.items() if value is not ...}


def _completion(finding_id: str, **overrides) -> dict:
    return {"id": finding_id, **_content(**overrides)}


def _completed(*awaiting: dict, completions=(), **extra):
    validated = _validated(*awaiting)
    return recheck.recheck(
        validated, {"S1": FEATURE}, {"completions": list(completions), **extra}
    )


def test_a_finding_completed_with_every_content_field_is_reported_with_its_raiser():
    result = _completed(_awaiting("F1"), completions=[_completion("F1")])

    (finding,) = result.accepted
    assert finding["id"] == "F1"
    assert finding["raised_by"] == [CRITIC_1]
    assert finding["citations"] == [{"source": "S1", "quote": "Transfer succeeds"}]
    assert finding["consequence"] == "Overdrafts ship untested"
    assert "needs_completion" not in finding
    assert result.rejected == []


@pytest.mark.parametrize(
    ("completions", "reason"),
    [
        ([_completion("F1", consequence=...)], "missing consequence"),
        ([_completion("F1", suggested_rewrite=...)], "missing suggested_rewrite"),
        ([_completion("F1", issue="  ")], "missing issue"),
        ([_completion("F1", alternative=...)], "missing alternative"),
        (
            [
                _completion(
                    "F1",
                    suggested_rewrite={
                        "source": "S1",
                        "target": "Nowhere",
                        "action": "delete",
                    },
                )
            ],
            "rewrite target not found in S1",
        ),
        ([], "not completed"),
        ([_completion("F2")], "not completed"),
    ],
)
def test_a_finding_that_completion_leaves_incomplete_is_rejected_with_its_reason(
    completions, reason
):
    result = _completed(_awaiting("F1"), completions=completions)

    assert result.accepted == []
    assert result.rejected[-1]["reason"] == reason
    assert result.rejected[-1]["raised_by"] == [CRITIC_1]
    assert result.rejected[-1]["quotes"] == ["Transfer succeeds"]


def test_a_completion_is_checked_in_full_like_any_finding():
    forged = _completion(
        "F1",
        classification={
            "class": "inferable",
            "resolution": "Reject",
            "rationale": "Obvious",
        },
    )

    (finding,) = _completed(_awaiting("F1"), completions=[forged]).accepted

    assert finding["classification"]["class"] == "requires-stakeholder-input"


def test_a_completion_changes_content_fields_only():
    completion = _completion(
        "F1",
        category="conflict",
        citations=[{"source": "S1", "quote": "Scenario"}],
        raised_by=["someone-else"],
        notes=["planted"],
        needs_completion=True,
    )

    (finding,) = _completed(_awaiting("F1"), completions=[completion]).accepted

    assert finding["category"] == "gap"
    assert finding["citations"] == [{"source": "S1", "quote": "Transfer succeeds"}]
    assert finding["raised_by"] == [CRITIC_1]
    assert "notes" not in finding
    assert "needs_completion" not in finding


def test_a_completion_for_a_finding_that_does_not_await_one_is_rejected_and_ignored():
    complete = _finding(
        "F1", citations=[{"source": "S1", "quote": "Transfer succeeds"}]
    )
    complete["suggested_rewrite"]["target"] = "Transfer succeeds"

    result = _completed(complete, completions=[_completion("F1", issue="Overwritten")])

    assert [f["issue"] for f in result.accepted] == [
        "The delivery window is not defined"
    ]
    assert result.rejected == [
        {
            "raised_by": [],
            "reason": "completion for F1 does not await completion",
            "issue": "Completion of F1",
            "quotes": [],
        }
    ]


def test_a_completion_for_an_unknown_finding_is_rejected():
    result = _completed(
        _awaiting("F1"), completions=[_completion("F1"), _completion("F7")]
    )

    assert len(result.accepted) == 1
    assert [r["reason"] for r in result.rejected] == [
        "completion names unknown finding F7"
    ]


def test_a_second_completion_of_one_finding_is_rejected_and_the_first_applies():
    result = _completed(
        _awaiting("F1"),
        completions=[_completion("F1"), _completion("F1", issue="Second")],
    )

    assert [f["issue"] for f in result.accepted] == [
        "No scenario covers a failed transfer"
    ]
    assert [r["reason"] for r in result.rejected] == ["duplicate completion for F1"]


@pytest.mark.parametrize("entry", [None, "F1", ["F1"], {}, {"id": 1}, {"id": ["F1"]}])
def test_a_malformed_completion_is_rejected_not_raised(entry):
    result = _completed(_awaiting("F1"), completions=[entry, _completion("F1")])

    assert len(result.accepted) == 1
    assert [r["reason"] for r in result.rejected] == ["malformed completion"]


def test_a_flag_set_on_an_ordinary_finding_after_validation_still_needs_completion():
    forged = _finding("F1", needs_completion=True)

    result = _recheck(_validated(forged))

    assert result.accepted == []
    assert [r["reason"] for r in result.rejected] == ["not completed"]


def test_a_false_flag_is_dropped_from_the_report_finding():
    result = _recheck(_validated(_finding("F1", needs_completion=False)))

    assert "needs_completion" not in result.accepted[0]


def test_completed_findings_take_part_in_overlap_groups_and_merges():
    sources = {"S1": "Scenario: Transfer succeeds\nScenario: Transfer fails"}
    first = _awaiting("F1", CRITIC_1, "Transfer succeeds")
    second = _awaiting("F2", CRITIC_2, "Scenario: Transfer succeeds")

    result = recheck.recheck(
        _validated(first, second),
        sources,
        {
            "completions": [_completion("F1"), _completion("F2")],
            "merges": [{"merged_from": ["F1", "F2"]}],
        },
    )

    (merged,) = result.accepted
    assert merged["raised_by"] == [CRITIC_1, CRITIC_2]
    assert result.undecided_groups == 0


def test_an_uncompleted_finding_is_in_no_group_and_a_merge_naming_it_is_rejected():
    sources = {"S1": "Scenario: Transfer succeeds"}
    first = _awaiting("F1", CRITIC_1, "Transfer succeeds")
    second = _awaiting("F2", CRITIC_2, "Scenario: Transfer succeeds")

    result = recheck.recheck(
        _validated(first, second),
        sources,
        {"completions": [_completion("F1")], "merges": [{"merged_from": ["F1", "F2"]}]},
    )

    assert [f["id"] for f in result.accepted] == ["F1"]
    assert [r["reason"] for r in result.rejected] == [
        "not completed",
        "merge names unknown finding F2",
    ]
    assert result.undecided_groups == 0


@pytest.mark.parametrize("finding_id", [["F1"], {"a": 1}, 7, None])
def test_an_awaiting_finding_with_an_id_that_is_not_text_is_rejected_not_raised(
    finding_id,
):
    awaiting = {**_awaiting("F1"), "id": finding_id}

    result = _completed(awaiting, completions=[_completion("F1")])

    assert result.accepted == []
    assert [r["reason"] for r in result.rejected][-1] == "not completed"
