"""The optional `near` constraint of a `finding_ids` entry.

A kind-level keyword list says what sort of defect a finding reports; `near` says
where. A finding is near when its text names one of the entry's `names` as a whole
word or phrase, or when its `file` and `line` fall within `within` lines of one of
its `places`.
"""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

SCRIPTS = REPO_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from eval_grade import finding_id_problems
from eval_graders.finding_ids import ENTRY_KEYS, grade_finding_ids

KIND_WORDS = ["rounds", "rounding"]
NEAR = {
    "names": ["line_total", "criterion 3"],
    "places": [{"file": "src/billing.py", "line": 19}],
    "within": 5,
}


def spec_with(near: dict | None, *, text_fields: list[str] | None = None) -> dict:
    entry = {"id": "target", "anyOf": KIND_WORDS}
    if near is not None:
        entry["near"] = near
    if text_fields is not None:
        entry["textFields"] = text_fields
    return {
        "grader": "finding_ids",
        "findingFields": ["issues"],
        "expectedFindingIds": [entry],
    }


def passes(finding: dict, near: dict | None = NEAR, **spec_args) -> bool:
    return grade_finding_ids(spec_with(near, **spec_args), {"issues": [finding]}) == []


def finding(message: str, **fields) -> dict:
    return {"severity": "warning", "message": message, **fields}


def test_a_finding_that_names_the_site_and_the_kind_passes():
    assert passes(finding("line_total rounds half to even"))


def test_a_finding_with_the_kind_word_but_no_site_or_place_fails():
    assert not passes(finding("rounding is inconsistent here", file="other.py"))


def test_a_finding_that_names_the_site_but_not_the_kind_fails():
    assert not passes(finding("line_total could use a clearer name"))


def test_a_finding_in_the_right_file_near_the_line_passes_without_naming_the_site():
    assert passes(finding("rounds half to even", file="src/billing.py", line=24))


@pytest.mark.parametrize("file", ["billing.py", "repo/src/billing.py"])
def test_a_file_with_the_same_path_ending_as_a_place_counts(file: str):
    assert passes(finding("rounds half to even", file=file, line=19))


@pytest.mark.parametrize(
    ("file", "line"),
    [
        ("src/billing.py", 25),
        ("src/billing.py", 13),
        ("src/other.py", 19),
        ("src/old_billing.py", 19),
    ],
    ids=["too late", "too early", "other file", "name merely ends alike"],
)
def test_a_finding_outside_the_window_or_in_another_file_fails(file: str, line: int):
    assert not passes(finding("rounds half to even", file=file, line=line))


@pytest.mark.parametrize(
    "line",
    [None, "19", "19-22", [19, 22], {"start": 19}, True, 19.0],
    ids=["null", "string", "range string", "range list", "mapping", "bool", "float"],
)
def test_a_line_that_is_not_an_integer_never_counts_and_never_crashes(line):
    assert not passes(finding("rounds half to even", file="src/billing.py", line=line))


def test_a_finding_with_no_line_or_file_fails_unless_it_names_the_site():
    assert not passes(finding("rounds half to even"))
    assert not passes(finding("rounds half to even", file="src/billing.py"))


def test_a_name_matches_a_whole_word_not_a_longer_one():
    near = {"names": ["total"]}
    assert passes(finding("the total rounds half to even"), near)
    assert not passes(finding("the subtotal rounds half to even"), near)
    assert not passes(finding("the totals rounds half to even"), near)


def test_a_numbered_name_does_not_match_a_longer_number():
    near = {"names": ["criterion 1"]}
    assert passes(finding("criterion 1 rounds wrongly"), near)
    assert passes(finding("rounds wrongly (criterion 1)"), near)
    assert not passes(finding("criterion 10 rounds wrongly"), near)


@pytest.mark.parametrize("name", ["AC-3", "criterion #3", "`with self._lock`", "<="])
def test_a_name_that_starts_or_ends_in_a_symbol_still_matches(name: str):
    assert passes(finding(f"rounds half to even, see {name} here"), {"names": [name]})


def test_a_name_is_matched_without_regard_to_case():
    assert passes(finding("LINE_TOTAL rounds half to even"), NEAR)


def test_names_are_searched_only_in_the_text_fields_the_entry_names():
    quoted = finding("rounds half to even", file="elsewhere.py", echo="line_total")
    assert passes(quoted, NEAR | {"places": []})
    assert not passes(quoted, NEAR | {"places": []}, text_fields=["message"])


def test_an_entry_without_near_grades_as_before():
    assert passes(finding("rounds half to even"), None)
    assert not passes(finding("unrelated"), None)


def test_near_alone_never_makes_an_entry_match():
    spec = {
        "findingFields": ["issues"],
        "expectedFindingIds": [{"id": "target", "near": NEAR}],
    }

    assert grade_finding_ids(spec, {"issues": [finding("line_total")]}) != []


def test_an_empty_near_matches_nothing():
    assert not passes(finding("rounds half to even", file="a.py", line=1), {})


def test_a_window_defaults_to_the_exact_line():
    near = {"places": [{"file": "a.py", "line": 7}]}
    assert passes(finding("rounds", file="a.py", line=7), near)
    assert not passes(finding("rounds", file="a.py", line=8), near)


def test_a_place_with_its_own_window_replaces_the_entrys_window():
    near = {
        "places": [
            {"file": "src/a.py", "line": 20},
            {"file": "docs/spec.md", "line": 7, "within": 0},
        ],
        "within": 5,
    }

    assert passes(finding("rounds", file="src/a.py", line=25), near)
    assert not passes(finding("rounds", file="src/a.py", line=26), near)
    assert passes(finding("rounds", file="docs/spec.md", line=7), near)
    assert not passes(finding("rounds", file="docs/spec.md", line=8), near)


def test_a_place_window_that_is_not_an_integer_never_matches():
    near = {"places": [{"file": "a.py", "line": 7, "within": "9"}], "within": 5}

    assert not passes(finding("rounds", file="a.py", line=7), near)


def test_the_miss_message_names_the_near_constraint():
    (fail,) = grade_finding_ids(spec_with(NEAR), {"issues": []})

    assert "near" in fail and "line_total" in fail


def test_near_is_an_entry_key_the_corpus_validator_knows():
    assert "near" in ENTRY_KEYS


def entry_problems(near) -> list[str]:
    entry = {"id": "t", "anyOf": ["x"], "near": near}
    return finding_id_problems(
        "x", {"findingFields": ["issues"], "expectedFindingIds": [entry]}
    )


def test_the_corpus_validator_accepts_a_well_formed_near():
    assert entry_problems(NEAR) == []
    assert entry_problems({"names": ["a"]}) == []
    assert entry_problems({"places": [{"file": "a.py", "line": 1}]}) == []
    assert entry_problems({"places": [{"file": "a.py", "line": 1, "within": 0}]}) == []


@pytest.mark.parametrize(
    "near",
    [
        "a.py",
        [],
        {},
        {"names": "a"},
        {"names": []},
        {"names": [3]},
        {"names": [""]},
        {"places": [{"file": "a.py"}]},
        {"places": [{"file": "a.py", "line": "3"}]},
        {"places": [{"file": "a.py", "line": 0}]},
        {"places": [{"file": 3, "line": 3}]},
        {"places": [{"file": "a.py", "line": 3, "extra": 1}]},
        {"places": [{"file": "a.py", "line": 3, "within": -1}]},
        {"places": [{"file": "a.py", "line": 3, "within": "2"}]},
        {"places": [{"file": "a.py", "line": 3, "within": True}]},
        {"places": "a.py:3"},
        {"names": ["a"], "within": -1},
        {"names": ["a"], "within": "2"},
        {"names": ["a"], "within": None},
        {"places": [{"file": "a.py", "line": 3, "within": None}]},
        {"names": ["a"], "nearby": 2},
    ],
)
def test_the_corpus_validator_rejects_a_malformed_near(near):
    problems = entry_problems(near)

    assert len(problems) == 1 and "near" in problems[0], problems
