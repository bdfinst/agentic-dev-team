"""The vet arm (#2664): per-case prompts, its place in a lens run, and the vet-vs-roster comparison."""

from __future__ import annotations

import dataclasses

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_artifacts import CORRECTNESS, GENERALIST
from lens_run import arm_blocks, reply_by_case, run_lens, trials_by_case
from lens_validation import estimate, vet_arm, vet_compare
from lens_world import CLEAN_CASE, FINDING_CASES, LENS, OUTSIDE_CASE
from model_effort.arm import Arm, SystemPrompt
from model_effort.artifact_read import TrialRecord
from model_effort.errors import UsageError
from model_effort.fixtures import FixtureKind, ResolvedFixture
from model_effort.outcome import TrialKind

from _repo_root import REPO_ROOT

OWN_CASES = (*FINDING_CASES, CLEAN_CASE)
BASE = SystemPrompt("base prompt", "base.md")
OWN = SystemPrompt("case prompt", "case.md")


def test_for_case_runs_the_cases_own_prompt():
    arm = Arm("vet", "opus", "high", BASE, (("a", OWN),))
    assert arm.for_case("a").prompt == OWN
    assert arm.for_case("a").case_prompts == ()
    assert arm.for_case("b").prompt == BASE


def test_for_case_on_an_arm_without_case_prompts_is_the_arm():
    arm = Arm("lens", "opus", "high", BASE)
    assert arm.for_case("a") is arm


def test_case_prompts_enter_the_estimate_digest_only_when_present(tmp_path):
    case = tmp_path / "a.py"
    case.write_text("x = 1\n")
    fixture = ResolvedFixture("a", case, FixtureKind.FILE, False)
    plain = Arm("vet", "opus", "high", BASE)
    with_cases = dataclasses.replace(plain, case_prompts=(("a", OWN),))
    changed = dataclasses.replace(
        plain, case_prompts=(("a", SystemPrompt("other", "case.md")),)
    )
    digests = {
        estimate._inputs_sha256(arm, [fixture]) for arm in (plain, with_cases, changed)
    }
    assert len(digests) == 3


def _fixture(tmp_path, name: str) -> ResolvedFixture:
    path = tmp_path / name
    path.write_text("body\n")
    return ResolvedFixture(path.stem, path, FixtureKind.FILE, False)


def test_vet_arm_prompt_holds_the_reviewer_core_and_matching_cards(tmp_path):
    arm = vet_arm.build_vet_arm("js-fp-review", [_fixture(tmp_path, "cart.ts")])
    ((stem, prompt),) = arm.case_prompts
    assert stem == "cart"
    for part in ("# Changed-code vetter", "# vet core", "# js-fp-review card"):
        assert part in prompt.text
    assert "# arch-review card" not in prompt.text
    assert "`${CLAUDE_PLUGIN_ROOT}/knowledge/`" in prompt.text
    assert (arm.model, arm.effort) == ("opus", "high")


def test_vet_arm_uses_the_lens_partitions_reviewer(tmp_path):
    arm = vet_arm.build_vet_arm("arch-review", [_fixture(tmp_path, "svc.py")])
    assert "# System vetter" in arm.require_prompt().text


def test_vet_arm_leaves_out_a_case_no_card_applies_to(tmp_path):
    empty = tmp_path / "empty-case"
    empty.mkdir()
    arm = vet_arm.build_vet_arm(
        "js-fp-review",
        [
            _fixture(tmp_path, "cart.ts"),
            ResolvedFixture("empty-case", empty, FixtureKind.DIRECTORY, False),
        ],
    )
    assert [stem for stem, _ in arm.case_prompts] == ["cart"]


def test_vet_arm_refuses_a_lens_without_a_card(tmp_path):
    with pytest.raises(UsageError, match="no card"):
        vet_arm.build_vet_arm("sql-review", [_fixture(tmp_path, "q.sql")])


def test_with_vet_runs_vet_on_the_lens_own_cases_with_each_case_prompt(lens_world):
    calls = []

    def canned_trial(fixture_path, config, _timeout):
        # A trial runs the arm as `for_case` gives it: one prompt, no table.
        assert config.arm.case_prompts == ()
        calls.append((config.arm.label, fixture_path.stem, config.arm.prompt.text))
        return reply_by_case(config.arm.label, fixture_path.stem, 1)

    deps = dataclasses.replace(lens_world.deps, run_trial=canned_trial)
    exit_code = run_lens(
        lens_world, deps, "--lens", LENS, "--with-vet", "--cases", OUTSIDE_CASE
    )

    assert exit_code == 0
    vet_calls = [(stem, text) for label, stem, text in calls if label == "vet"]
    assert sorted({stem for stem, _ in vet_calls}) == sorted(OWN_CASES)
    assert all(f"# {LENS} card" in text for _, text in vet_calls)
    blocks = arm_blocks(lens_world.written())
    assert set(blocks) == {GENERALIST, CORRECTNESS, LENS, "vet"}
    assert sorted(trials_by_case(blocks["vet"])) == sorted(OWN_CASES)


RUNNER_CASE = "vr-runner-unit-mismatch"
SPLIT_BUDGET = 4000


def _runner_fixture() -> ResolvedFixture:
    path = REPO_ROOT / "evals" / "fixtures" / RUNNER_CASE
    return ResolvedFixture(RUNNER_CASE, path, FixtureKind.DIRECTORY, False)


def test_vet_split_arm_carries_only_the_card_group_that_holds_the_lens_card():
    whole = vet_arm.build_vet_arm("correctness-review", [_runner_fixture()])
    split = vet_arm.build_vet_arm(
        "correctness-review", [_runner_fixture()], SPLIT_BUDGET
    )
    (_stem, whole_prompt), (_stem2, split_prompt) = (
        whole.case_prompts[0],
        split.case_prompts[0],
    )
    assert (whole.label, split.label) == ("vet", "vet-split")
    assert "# correctness-review card" in split_prompt.text
    assert "# test-review card" in whole_prompt.text
    assert "# test-review card" not in split_prompt.text


def test_vet_split_arm_leaves_out_a_case_that_does_not_select_the_lens_card(
    tmp_path,
):
    python_case = _fixture(tmp_path, "cart.py")
    whole = vet_arm.build_vet_arm("js-fp-review", [python_case])
    assert [stem for stem, _ in whole.case_prompts] == ["cart"]
    with pytest.raises(UsageError, match="no vet card applies"):
        vet_arm.build_vet_arm("js-fp-review", [python_case], SPLIT_BUDGET)


def test_vet_group_budget_adds_the_split_arm_beside_the_vet_arm(lens_world):
    def canned_trial(fixture_path, config, _timeout):
        return reply_by_case(config.arm.label, fixture_path.stem, 1)

    deps = dataclasses.replace(lens_world.deps, run_trial=canned_trial)
    exit_code = run_lens(
        lens_world, deps, "--lens", LENS, "--with-vet", "--vet-group-budget", "4000"
    )

    assert exit_code == 0
    blocks = arm_blocks(lens_world.written())
    assert {"vet", "vet-split"} <= set(blocks)
    assert sorted(trials_by_case(blocks["vet-split"])) == sorted(
        trials_by_case(blocks["vet"])
    )


def test_vet_group_budget_needs_with_vet(lens_world):
    with pytest.raises(SystemExit) as raised:
        run_lens(
            lens_world, lens_world.deps, "--lens", LENS, "--vet-group-budget", "4000"
        )
    assert raised.value.code == 2


def _trial(arm: str, case: str, index: int, kind: TrialKind, cost: float = 0.1):
    return TrialRecord(arm, case, index, kind, None, None, cost, True, 1.0)


def _run(lens: str, trials, own, clean):
    from lens_validation.lens_run import LensRun

    return LensRun(
        "run-" + lens, lens, frozenset(own), frozenset(clean), tuple(trials), 3
    )


def _three(arm, case, kind, cost=0.1):
    return [_trial(arm, case, i, kind, cost) for i in (1, 2, 3)]


M, X = TrialKind.MATCH, TrialKind.MISS


def test_compare_counts_catches_false_positives_and_undispatched_cases():
    trials = [
        *_three("naming-review", "f1", M), *_three("vet", "f1", M),
        *_three("naming-review", "f2", M), *_three("vet", "f2", X),
        *_three("naming-review", "f3", X),  # vet never dispatched on f3
        # On a clean case a match is the clean answer and a miss a false positive.
        *_three("naming-review", "c1", M), *_three("vet", "c1", X),
    ]  # fmt: skip
    run = _run("naming-review", trials, {"f1", "f2", "f3", "c1"}, {"c1"})
    (lens,) = vet_compare.compare(
        [run], lambda f: ["naming-review"], lambda f: ["changed-code"],
        {"naming-review": "changed-code"}, files_of=lambda c: ["a.py"],
    ).lenses  # fmt: skip
    assert (lens.finding_cases, lens.lens_catches, lens.vet_catches) == (3, 2, 1)
    assert (lens.clean_cases, lens.lens_false_positives, lens.vet_false_positives) == (
        1,
        0,
        1,
    )
    assert lens.vet_undispatched == 1


def _priced(vet_cost: float, vet_kind: TrialKind):
    trials = [
        *_three("naming-review", "f1", M, cost=0.05),
        *_three("vet", "f1", vet_kind, cost=vet_cost),
    ]
    run = _run("naming-review", trials, {"f1"}, set())
    return vet_compare.compare(
        [run],
        lambda f: ["naming-review", "security-review"],
        lambda f: ["changed-code"],
        {"naming-review": "changed-code"},
        files_of=lambda c: ["a.py"],
        fallback_cost={"security-review": 0.15},
    )


def test_compare_prices_a_review_as_every_dispatched_lens_against_each_vet_partition():
    result = _priced(0.12, M)
    assert result.roster_cost_per_review == pytest.approx(0.20)
    assert result.vet_cost_per_review == pytest.approx(0.12)
    assert result.adopt_vet


def test_vet_is_not_adopted_when_it_costs_more():
    assert not _priced(0.25, M).adopt_vet


def test_vet_is_not_adopted_when_it_catches_less():
    assert not _priced(0.12, X).adopt_vet


def test_an_unpriced_roster_lens_leaves_the_review_out():
    trials = [*_three("naming-review", "f1", M), *_three("vet", "f1", M)]
    result = vet_compare.compare(
        [_run("naming-review", trials, {"f1"}, set())],
        lambda f: ["naming-review", "doc-review"],
        lambda f: ["changed-code"],
        {"naming-review": "changed-code"},
        files_of=lambda c: ["a.py"],
    )
    assert result.unpriced == ("doc-review",)
    assert result.priced_reviews == 0
    assert not result.adopt_vet


def test_compare_prices_a_split_review_as_one_reviewer_per_card_group():
    trials = [
        *_three("naming-review", "f1", M, cost=0.05),
        *_three("vet-split", "f1", M, cost=0.04),
    ]
    result = vet_compare.compare(
        [_run("naming-review", trials, {"f1"}, set())],
        lambda f: ["naming-review"],
        lambda f: ["changed-code", "changed-code", "changed-code"],
        {"naming-review": "changed-code"},
        files_of=lambda c: ["a.py"],
        vet_label="vet-split",
    )
    assert result.vet_cost_per_review == pytest.approx(0.12)
    assert result.lenses[0].vet_catches == 1


def test_selectors_name_a_partition_once_per_card_group():
    files = sorted(
        p.relative_to(_runner_fixture().path).as_posix()
        for p in _runner_fixture().path.rglob("*")
        if p.is_file()
    )
    _roster, whole, _parts = vet_compare.selectors()
    _roster, split, _parts = vet_compare.selectors(SPLIT_BUDGET)
    assert whole(files) == ["changed-code", "system"]
    assert split(files).count("changed-code") > 1
    assert split(files).count("system") == 1
