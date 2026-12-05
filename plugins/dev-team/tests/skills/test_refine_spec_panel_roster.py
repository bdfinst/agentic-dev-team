"""Tests for skills/refine-spec/scripts/panel_roster.py.

Covers the roster, one Panel coverage entry per panelist, when a review is
partial, the report flags, and the next step.
"""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import panel_roster as pr

REQUIRED = [
    "plan-review-acceptance",
    "plan-review-strategic",
    "plan-review-design",
    "plan-review-ux",
]
CONDITIONAL = [
    "security-engineer",
    "gherkin-quality-critic-1",
    "gherkin-quality-critic-2",
]


def _ran() -> dict:
    return {"status": "ran", "reason": None}


def _skipped(reason: str) -> dict:
    return {"status": "skipped", "reason": reason}


def _failed(reason: str) -> dict:
    return {"status": "failed", "reason": reason}


def _complete_panel() -> dict:
    """Every required panelist ran; every conditional one was skipped."""
    panel = {name: _ran() for name in REQUIRED}
    panel["security-engineer"] = _skipped("no security surface")
    panel["gherkin-quality-critic-1"] = _skipped("no Gherkin")
    panel["gherkin-quality-critic-2"] = _skipped("no Gherkin")
    return panel


def _entry(entries, name: str) -> pr.CoverageEntry:
    (entry,) = [entry for entry in entries if entry.panelist == name]
    return entry


def test_roster_lists_the_four_required_then_the_three_conditional_panelists():
    assert pr.REQUIRED_PANELISTS == tuple(REQUIRED)
    assert [p.name for p in pr.ROSTER] == REQUIRED + CONDITIONAL
    assert [p.name for p in pr.ROSTER if p.required] == REQUIRED


def test_coverage_has_one_entry_per_roster_panelist_in_roster_order():
    entries = pr.coverage(_complete_panel(), {})

    assert [entry.panelist for entry in entries] == REQUIRED + CONDITIONAL


@pytest.mark.parametrize(
    "missing",
    ["plan-review-design", "security-engineer", "gherkin-quality-critic-1"],
)
def test_a_panelist_with_no_result_and_no_skip_reason_is_not_run(missing):
    panel = _complete_panel()
    del panel[missing]

    entries = pr.coverage(panel, {})

    assert _entry(entries, missing) == pr.CoverageEntry(missing, "not run", None, None)
    assert pr.is_partial(entries) is True


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("security-engineer", "no security surface"),
        ("plan-review-ux", "no user-facing surface"),
    ],
)
def test_a_skipped_panelist_keeps_its_reason_and_does_not_make_the_review_partial(
    name, reason
):
    panel = _complete_panel()
    panel[name] = _skipped(reason)

    entries = pr.coverage(panel, {})

    assert _entry(entries, name) == pr.CoverageEntry(name, "skipped", reason, None)
    assert pr.is_partial(entries) is False


def test_a_failed_panelist_keeps_its_reason_and_makes_the_review_partial():
    panel = _complete_panel()
    panel["plan-review-design"] = _failed("timeout")

    entries = pr.coverage(panel, {})

    assert _entry(entries, "plan-review-design") == pr.CoverageEntry(
        "plan-review-design", "failed", "timeout", None
    )
    assert pr.is_partial(entries) is True


def test_a_complete_review_is_not_partial():
    assert pr.is_partial(pr.coverage(_complete_panel(), {})) is False


@pytest.mark.parametrize(
    "stored",
    [{"status": "maybe", "reason": None}, "ran", None, {}],
)
def test_a_panel_entry_with_an_unknown_status_counts_as_failed(stored):
    panel = _complete_panel()
    panel["plan-review-ux"] = stored

    entry = _entry(pr.coverage(panel, {}), "plan-review-ux")

    assert (entry.status, entry.reason) == ("failed", "invalid panel status")


@pytest.mark.parametrize(
    "stored",
    [
        {"status": "failed"},
        {"status": "failed", "reason": "  "},
        {"status": "skipped", "reason": 3},
        {"status": "skipped", "reason": None},
    ],
)
def test_a_failed_or_skipped_entry_without_a_reason_counts_as_invalid(stored):
    panel = _complete_panel()
    panel["plan-review-ux"] = stored

    entry = _entry(pr.coverage(panel, {}), "plan-review-ux")

    assert (entry.status, entry.reason) == ("failed", "invalid panel status")


def test_a_panelist_off_the_roster_is_ignored():
    panel = {**_complete_panel(), "stray-agent": _ran()}

    assert "stray-agent" not in [e.panelist for e in pr.coverage(panel, {})]


# --- the security trigger ----------------------------------------------------


@pytest.mark.parametrize(
    ("triggers", "expected"),
    [
        (
            {"security-engineer": {"quote": "sign in", "source": "S1"}},
            {"quote": "sign in", "source": "S1"},
        ),
        (
            {"security-engineer": {"error": "trigger quote not found"}},
            {"error": "trigger quote not found"},
        ),
        (
            {"security-engineer": {"error": "trigger quote missing"}},
            {"error": "trigger quote missing"},
        ),
        ({}, {"error": "trigger quote missing"}),
        ({"security-engineer": "junk"}, {"error": "trigger quote missing"}),
        ({"security-engineer": {}}, {"error": "trigger quote missing"}),
        ({"security-engineer": {"quote": "x"}}, {"error": "trigger quote missing"}),
        ({"security-engineer": {"source": "S1"}}, {"error": "trigger quote missing"}),
    ],
)
def test_security_engineer_that_ran_carries_its_trigger_result(triggers, expected):
    panel = {**_complete_panel(), "security-engineer": _ran()}

    entry = _entry(pr.coverage(panel, triggers), "security-engineer")

    assert (entry.status, entry.trigger) == ("ran", expected)


def test_security_engineer_that_was_skipped_has_no_trigger_entry():
    triggers = {"security-engineer": {"quote": "sign in", "source": "S1"}}

    entry = _entry(pr.coverage(_complete_panel(), triggers), "security-engineer")

    assert entry.trigger is None


def test_other_panelists_never_carry_a_trigger():
    triggers = {"plan-review-ux": {"quote": "x", "source": "S1"}}

    entry = _entry(pr.coverage(_complete_panel(), triggers), "plan-review-ux")

    assert entry.trigger is None


# --- flags -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("partial", "worktree", "flags"),
    [
        (False, {"changed": [], "agent_memory": []}, []),
        (True, {"changed": [], "agent_memory": []}, ["partial"]),
        (
            False,
            {"changed": ["notes.txt"], "agent_memory": []},
            ["working tree changed"],
        ),
        (
            False,
            {
                "changed": [],
                "agent_memory": [".claude/agent-memory/security-engineer/m.md"],
            },
            ["agent memory updated"],
        ),
        (
            True,
            {"changed": ["a"], "agent_memory": ["b"]},
            ["partial", "working tree changed", "agent memory updated"],
        ),
        (False, {}, []),
    ],
)
def test_flags_follow_partial_and_the_worktree_comparison(partial, worktree, flags):
    assert pr.flags(partial, worktree) == flags


# --- next step ---------------------------------------------------------------


def _next(panel: dict, questions: int) -> pr.NextStep:
    return pr.next_step(pr.coverage(panel, {}), questions)


def test_a_failed_panelist_means_re_run_and_names_it():
    panel = {**_complete_panel(), "plan-review-design": _failed("timeout")}

    assert _next(panel, 0) == pr.NextStep("rerun", ("plan-review-design",), ())


def test_a_failed_panelist_wins_over_remaining_questions():
    panel = {**_complete_panel(), "plan-review-design": _failed("timeout")}

    assert _next(panel, 3).kind == "rerun"


def test_a_panelist_that_did_not_run_means_the_review_is_incomplete():
    panel = _complete_panel()
    del panel["plan-review-strategic"]

    assert _next(panel, 0) == pr.NextStep("incomplete", (), ("plan-review-strategic",))


def test_a_not_run_panelist_wins_over_remaining_questions():
    panel = _complete_panel()
    del panel["plan-review-strategic"]

    assert _next(panel, 2).kind == "incomplete"


def test_a_failed_and_a_not_run_panelist_are_both_named():
    panel = {**_complete_panel(), "plan-review-design": _failed("timeout")}
    del panel["plan-review-strategic"]

    assert _next(panel, 0) == pr.NextStep(
        "rerun", ("plan-review-design",), ("plan-review-strategic",)
    )


def test_remaining_questions_mean_update_the_spec_and_re_run():
    assert _next(_complete_panel(), 1) == pr.NextStep("answer-questions", (), ())


def test_no_failure_and_no_question_means_specs():
    assert _next(_complete_panel(), 0) == pr.NextStep("specs", (), ())


# --- undecided overlap groups ------------------------------------------------


@pytest.mark.parametrize(
    ("undecided", "flags"),
    [(0, []), (1, ["duplicates not reviewed"]), (3, ["duplicates not reviewed"])],
)
def test_the_duplicates_flag_follows_the_count_of_undecided_groups(undecided, flags):
    assert pr.flags(False, {}, undecided) == flags


def test_the_duplicates_flag_prints_after_the_others():
    worktree = {"changed": ["a"], "agent_memory": ["b"]}

    assert pr.flags(True, worktree, 2) == [
        "partial",
        "working tree changed",
        "agent memory updated",
        "duplicates not reviewed",
    ]
