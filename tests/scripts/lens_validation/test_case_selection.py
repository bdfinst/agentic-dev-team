"""Which cases a lens run covers: the lens's own, the extras an operator adds, and the ones left out."""

from __future__ import annotations

import json
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_validation import cases
from lens_world import (
    CLEAN_CASE,
    FINDING_CASES,
    LENS,
    OTHER_LENS,
    OUTSIDE_CASE,
    finding_block,
    write_case,
)
from model_effort.errors import UsageError

ROSTER = (LENS, OTHER_LENS)
UNCONVERTIBLE_BLOCK = {"expectedStatus": "fail", "severities": {"error": {"min": 1}}}
UNCONVERTIBLE_CASE = "no-keywords"
TASK = "Review {fixture} for lost updates."


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    """The lens's own cases (two with findings, one clean) and one of another lens."""
    for name in ("expected", "fixtures"):
        (tmp_path / name).mkdir()
    for stem in FINDING_CASES:
        write_case(tmp_path, stem, LENS, finding_block("race"))
    write_case(tmp_path, CLEAN_CASE, LENS, {"expectedStatus": "pass"})
    write_case(tmp_path, OUTSIDE_CASE, OTHER_LENS, finding_block("assert"))
    return tmp_path


def select(root: Path, *extra: str, lens: str = LENS) -> cases.LensCases:
    return cases.select_cases(lens, ROSTER, root / "expected", root / "fixtures", extra)


def test_the_lenss_own_cases_run_in_sorted_order_finding_and_clean_alike(corpus):
    selected = select(corpus)

    assert selected.case_ids == tuple(sorted((*FINDING_CASES, CLEAN_CASE)))
    assert selected.own_case_ids == set(selected.case_ids)
    assert {
        case.case_id: case.grading.expects_no_finding for case in selected.entries
    } == {
        CLEAN_CASE: True,
        **dict.fromkeys(FINDING_CASES, False),
    }


def test_an_extra_case_follows_the_lenss_own_and_is_graded_by_its_own_lens(corpus):
    selected = select(corpus, OUTSIDE_CASE)

    assert selected.case_ids[-1] == OUTSIDE_CASE
    assert OUTSIDE_CASE not in selected.own_case_ids
    assert selected.entries[-1].grading_lens == OTHER_LENS


def test_a_stem_named_twice_runs_once(corpus):
    selected = select(corpus, OUTSIDE_CASE, OUTSIDE_CASE)

    assert selected.case_ids.count(OUTSIDE_CASE) == 1


def test_an_extra_case_that_is_already_one_of_the_lenss_own_is_not_added_again(corpus):
    selected = select(corpus, FINDING_CASES[0])

    assert selected.case_ids.count(FINDING_CASES[0]) == 1
    assert selected.case_ids == select(corpus).case_ids


def test_an_extra_case_with_no_expected_entry_is_refused(corpus):
    with pytest.raises(UsageError, match="unknown case 'never-written'"):
        select(corpus, "never-written")


def test_an_extra_case_with_no_fixture_is_refused(corpus):
    (corpus / "fixtures" / f"{OUTSIDE_CASE}.py").unlink()

    with pytest.raises(UsageError, match=f"unknown case '{OUTSIDE_CASE}'"):
        select(corpus, OUTSIDE_CASE)


def test_an_extra_case_with_no_block_for_a_lens_the_selector_can_return_is_refused(
    corpus,
):
    write_case(corpus, "orphan", "not-a-lens", finding_block("x"))

    with pytest.raises(UsageError, match=r"orphan.*no block for a lens"):
        select(corpus, "orphan")


def test_a_lens_with_no_expected_entry_has_no_case(corpus):
    with pytest.raises(UsageError, match="no case for lens 'arch-review'"):
        select(corpus, lens="arch-review")


def test_a_lens_whose_entries_have_no_fixture_has_no_case(corpus):
    for stem in (*FINDING_CASES, CLEAN_CASE):
        (corpus / "fixtures" / f"{stem}.py").unlink()

    with pytest.raises(UsageError, match=f"no case for lens '{LENS}'"):
        select(corpus)


def test_malformed_expected_json_for_an_extra_case_names_the_file(corpus):
    path = corpus / "expected" / f"{OUTSIDE_CASE}.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(UsageError, match="malformed expected entry"):
        select(corpus, OUTSIDE_CASE)


def test_malformed_expected_json_in_the_corpus_is_refused_not_skipped(corpus):
    (corpus / "expected" / "broken.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(UsageError, match=r"broken\.json"):
        select(corpus)


def test_a_cases_task_is_passed_through_to_its_graded_entry(corpus):
    write_case(corpus, "with-task", LENS, {**finding_block("race"), "task": TASK})

    selected = select(corpus)

    [case] = [case for case in selected.entries if case.case_id == "with-task"]
    assert case.task == TASK
    assert cases.graded_entry(LENS, case)["agents"][LENS]["task"] == TASK
    [plain] = [case for case in selected.entries if case.case_id == FINDING_CASES[0]]
    assert "task" not in cases.graded_entry(LENS, plain)["agents"][LENS]


@pytest.mark.parametrize("task", ["", "   ", 7])
def test_a_blank_or_non_text_task_is_dropped(corpus, task):
    write_case(corpus, "bad-task", LENS, {**finding_block("race"), "task": task})

    [case] = [case for case in select(corpus).entries if case.case_id == "bad-task"]

    assert case.task is None


def test_a_graded_entry_names_the_lens_under_test_whichever_lens_the_block_came_from(
    corpus,
):
    [outside] = [
        case
        for case in select(corpus, OUTSIDE_CASE).entries
        if case.case_id == OUTSIDE_CASE
    ]

    entry = cases.graded_entry(LENS, outside)

    assert list(entry["agents"]) == [LENS]
    assert entry["agents"][LENS]["grader"] == "finding_ids"
    assert json.loads(json.dumps(entry)) == entry


def test_a_lens_case_that_cannot_be_graded_is_skipped_and_listed(corpus):
    write_case(corpus, UNCONVERTIBLE_CASE, LENS, UNCONVERTIBLE_BLOCK)

    selected = select(corpus)

    assert UNCONVERTIBLE_CASE not in selected.case_ids
    assert UNCONVERTIBLE_CASE not in selected.own_case_ids
    [skipped] = selected.unconvertible
    assert skipped.case_id == UNCONVERTIBLE_CASE
    assert "mustMention" in skipped.reason
    assert UNCONVERTIBLE_CASE not in skipped.reason


def test_an_unconvertible_case_named_in_the_extra_cases_is_an_error(corpus):
    write_case(corpus, UNCONVERTIBLE_CASE, LENS, UNCONVERTIBLE_BLOCK)

    with pytest.raises(UsageError, match=f"'{UNCONVERTIBLE_CASE}'.*mustMention"):
        select(corpus, UNCONVERTIBLE_CASE)


def test_an_unconvertible_extra_case_from_another_lens_is_an_error(corpus):
    write_case(corpus, "other-unconvertible", OTHER_LENS, UNCONVERTIBLE_BLOCK)

    with pytest.raises(UsageError, match=r"other-unconvertible.*mustMention"):
        select(corpus, "other-unconvertible")


def test_a_lens_whose_every_case_is_unconvertible_has_no_case_and_says_why(corpus):
    for stem in (*FINDING_CASES, CLEAN_CASE):
        write_case(corpus, stem, LENS, UNCONVERTIBLE_BLOCK)

    with pytest.raises(UsageError, match=r"no case for lens.*mustMention"):
        select(corpus)
