"""The committed approval a live lens run needs, checked against a real git repository."""

from __future__ import annotations

import json
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from _audit_git_repo import git
from lens_approval import (
    APPROVER,
    ISSUE_COMMENT,
    approve,
    commit_file,
    estimate_hash,
    init_git_repo,
    record_document,
)
from lens_approval import (
    write_record as write_record_file,
)
from lens_costs import measured_world, model_of
from lens_run import CLEAN_VERDICT, run_lens, stdout_of, stubbed
from lens_validation import approval
from lens_validation.estimate import ArmEstimate, LensEstimate, SweepEstimate
from lens_validation.trial_costs import MeasuredArm, TrialCosts, render_trial_costs
from lens_world import CLEAN_CASE, FINDING_CASES, LENS, LensWorld
from model_effort.errors import UsageError
from model_effort.formatting import format_usd

LENS_A = LENS
LENS_B = "test-review"
# One lens, one arm, 9 trials at $0.50: the estimate is $4.50.
ESTIMATE_USD = 4.5
APPROVED_USD = 5.0


def sweep_of(lens: str = LENS_A, per_trial_usd: float = 0.5) -> SweepEstimate:
    arm = ArmEstimate("B-generalist", 9, per_trial_usd, "measured", "digest")
    return SweepEstimate((LensEstimate(lens, 3, (arm,)),))


@pytest.fixture
def approvals_dir(tmp_path: Path) -> Path:
    """An approvals directory inside a git repository of its own."""
    init_git_repo(tmp_path)
    directory = tmp_path / "approvals"
    directory.mkdir()
    return directory


def write_record(
    directory: Path,
    estimate: SweepEstimate,
    *,
    approved_usd: float = APPROVED_USD,
    recorded_hash: str | None = None,
    file_hash: str | None = None,
    committed: bool = True,
) -> Path:
    """Write the record for `estimate`; `file_hash` names the file, `recorded_hash` goes inside it.

    With `committed`, the record is committed to the repository holding `directory`.
    """
    path = write_record_file(
        directory,
        file_hash or estimate.hash,
        record_document(
            estimate.hash,
            [lens.lens for lens in estimate.lenses],
            approved_usd,
            recorded_hash=recorded_hash,
        ),
    )
    if committed:
        commit_file(directory.parent, path)
    return path


def refusal_of(estimate: SweepEstimate, directory: Path) -> str:
    with pytest.raises(UsageError) as refused:
        approval.require_approval(estimate, directory)
    return str(refused.value)


class TestRequireApproval:
    def test_a_committed_record_for_this_estimate_approves_it(self, approvals_dir):
        estimate = sweep_of()
        write_record(approvals_dir, estimate)

        record = approval.require_approval(estimate, approvals_dir)

        assert (record.approver, record.approved_usd, record.hash) == (
            APPROVER,
            APPROVED_USD,
            estimate.hash,
        )
        assert record.issue_comment_url == ISSUE_COMMENT

    def test_an_estimate_equal_to_the_approved_amount_is_approved(self, approvals_dir):
        estimate = sweep_of()
        write_record(approvals_dir, estimate, approved_usd=ESTIMATE_USD)

        assert (
            approval.require_approval(estimate, approvals_dir).approved_usd
            == ESTIMATE_USD
        )

    def test_the_ceiling_is_the_approved_amount_plus_the_margin(self, approvals_dir):
        estimate = sweep_of()
        write_record(approvals_dir, estimate)

        record = approval.require_approval(estimate, approvals_dir)

        assert record.ceiling_usd == pytest.approx(
            APPROVED_USD * (1 + approval.SPEND_CEILING_MARGIN)
        )

    def test_no_record_is_refused_with_how_to_get_one(self, approvals_dir):
        message = refusal_of(sweep_of(), approvals_dir)

        assert message.startswith(f"{approval.NO_APPROVAL}:")
        assert "To fix:" in message
        assert f"{sweep_of().hash}.json" in message

    def test_a_missing_approvals_directory_is_refused_as_no_approval(self, tmp_path):
        message = refusal_of(sweep_of(), tmp_path / "absent")

        assert message.startswith(f"{approval.NO_APPROVAL}:")

    def test_a_record_for_the_same_lenses_at_an_older_estimate_is_estimate_changed(
        self, approvals_dir
    ):
        write_record(approvals_dir, sweep_of(per_trial_usd=0.4))

        message = refusal_of(sweep_of(), approvals_dir)

        assert message.startswith(f"{approval.ESTIMATE_CHANGED}:")
        assert "To fix:" in message

    def test_a_record_for_other_lenses_does_not_make_this_estimate_changed(
        self, approvals_dir
    ):
        write_record(approvals_dir, sweep_of(lens=LENS_B))

        assert refusal_of(sweep_of(), approvals_dir).startswith(
            f"{approval.NO_APPROVAL}:"
        )

    def test_a_record_whose_hash_differs_from_the_estimate_is_estimate_changed(
        self, approvals_dir
    ):
        estimate = sweep_of()
        write_record(approvals_dir, estimate, recorded_hash="0" * 64)

        assert refusal_of(estimate, approvals_dir).startswith(
            f"{approval.ESTIMATE_CHANGED}:"
        )

    def test_a_record_git_does_not_track_is_not_committed(self, approvals_dir):
        estimate = sweep_of()
        write_record(approvals_dir, estimate, committed=False)

        message = refusal_of(estimate, approvals_dir)

        assert message.startswith(f"{approval.NOT_COMMITTED}:")
        assert "git add" in message

    def test_a_record_that_is_only_staged_is_not_committed(self, approvals_dir):
        estimate = sweep_of()
        path = write_record(approvals_dir, estimate, committed=False)
        git(approvals_dir, "add", "--", path.name)

        message = refusal_of(estimate, approvals_dir)

        assert message.startswith(f"{approval.NOT_COMMITTED}:")
        assert "git commit" in message

    def test_a_record_changed_after_it_was_committed_is_not_committed(
        self, approvals_dir
    ):
        estimate = sweep_of()
        write_record(approvals_dir, estimate, approved_usd=ESTIMATE_USD)
        write_record(
            approvals_dir, estimate, approved_usd=ESTIMATE_USD * 10, committed=False
        )

        assert refusal_of(estimate, approvals_dir).startswith(
            f"{approval.NOT_COMMITTED}:"
        )

    def test_a_record_changed_and_staged_after_it_was_committed_is_not_committed(
        self, approvals_dir
    ):
        estimate = sweep_of()
        path = write_record(approvals_dir, estimate, approved_usd=ESTIMATE_USD)
        write_record(
            approvals_dir, estimate, approved_usd=ESTIMATE_USD * 10, committed=False
        )
        git(approvals_dir, "add", "--", path.name)

        assert refusal_of(estimate, approvals_dir).startswith(
            f"{approval.NOT_COMMITTED}:"
        )

    def test_a_symlink_to_an_untracked_file_is_not_an_approval(
        self, approvals_dir, tmp_path
    ):
        estimate = sweep_of()
        target = write_record(tmp_path, estimate, committed=False)
        link = approvals_dir / f"{estimate.hash}.json"
        link.symlink_to(target)
        commit_file(approvals_dir.parent, link)

        message = refusal_of(estimate, approvals_dir)

        assert message.startswith(f"{approval.SYMLINKED}:")
        assert "To fix:" in message

    def test_an_approvals_directory_outside_the_repository_is_refused_even_with_a_committed_record(
        self, approvals_dir, tmp_path, monkeypatch
    ):
        estimate = sweep_of()
        write_record(approvals_dir, estimate)
        monkeypatch.setattr(approval, "REPO_ROOT", tmp_path / "some-other-repo")

        message = refusal_of(estimate, approvals_dir)

        assert message.startswith(f"{approval.OUTSIDE_REPO}:")
        assert "To fix:" in message

    def test_a_record_committed_in_a_nested_repository_is_not_committed_at_the_outer_head(
        self, tmp_path
    ):
        estimate = sweep_of()
        nested = tmp_path / ".cache" / "x"
        directory = nested / "approvals"
        directory.mkdir(parents=True)
        write_record(directory, estimate, committed=False)
        commit_file(nested, directory / f"{estimate.hash}.json")

        assert refusal_of(estimate, directory).startswith(f"{approval.NOT_COMMITTED}:")

    def test_a_record_outside_any_git_repository_is_not_committed(self, tmp_path):
        estimate = sweep_of()
        write_record(tmp_path, estimate, committed=False)

        assert refusal_of(estimate, tmp_path).startswith(f"{approval.NOT_COMMITTED}:")

    def test_a_machine_without_git_is_told_git_is_missing_not_that_the_record_is_uncommitted(
        self, approvals_dir, tmp_path, monkeypatch
    ):
        estimate = sweep_of()
        write_record(approvals_dir, estimate)
        monkeypatch.setenv("PATH", str(tmp_path / "no-binaries-here"))

        message = refusal_of(estimate, approvals_dir)

        assert message.startswith(f"{approval.GIT_UNAVAILABLE}:")
        assert approval.NOT_COMMITTED not in message
        assert "To fix:" in message

    def test_an_estimate_above_the_approved_amount_is_over_approved_usd(
        self, approvals_dir
    ):
        estimate = sweep_of()
        write_record(approvals_dir, estimate, approved_usd=ESTIMATE_USD - 0.01)

        message = refusal_of(estimate, approvals_dir)

        assert message.startswith(f"{approval.OVER_APPROVED}:")
        assert "less than the estimate it approves" in message
        assert (
            f"({format_usd(ESTIMATE_USD)}) but {APPROVER} approved only "
            f"{format_usd(ESTIMATE_USD - 0.01)}"
        ) in message
        assert "raise approved_usd" in message

    @pytest.mark.parametrize(
        ("content", "lead"),
        [
            ("{not json", "cannot be read"),
            ("[]", "is malformed"),
            (json.dumps({"approver": APPROVER}), "is malformed"),
            (
                json.dumps(
                    {**record_document("h", [LENS_A], 5.0), "approved_usd": "five"}
                ),
                "is malformed",
            ),
            (
                json.dumps({**record_document("h", [LENS_A], 5.0), "approved_usd": -1}),
                "is malformed",
            ),
            (
                json.dumps(
                    {**record_document("h", [LENS_A], 5.0), "approved_usd": True}
                ),
                "is malformed",
            ),
            (
                json.dumps({**record_document("h", [LENS_A], 5.0), "lenses": "x"}),
                "is malformed",
            ),
        ],
        ids=[
            "not-json",
            "not-an-object",
            "missing-fields",
            "approved-not-a-number",
            "approved-negative",
            "approved-a-boolean",
            "lenses-not-a-list",
        ],
    )
    def test_a_record_that_cannot_be_used_is_refused_naming_its_fields(
        self, approvals_dir, content, lead
    ):
        estimate = sweep_of()
        path = approvals_dir / f"{estimate.hash}.json"
        path.write_text(content, encoding="utf-8")
        commit_file(approvals_dir.parent, path)

        message = refusal_of(estimate, approvals_dir)

        assert f"{path} {lead}" in message
        assert "approved_usd" in message
        assert "To fix:" in message


# The CLI end to end, over a stub model, in a world that is a git repository of its own.

ESTIMATE_ONLY = "--estimate-only"
LENS_ARGS = ("--lens", LENS)
# Each baseline and the lens arm dispatch every one of the lens's own cases for 3 trials.
ARM_TRIALS = len((*FINDING_CASES, CLEAN_CASE)) * 3
RUN_TRIALS = 3 * ARM_TRIALS
PER_TRIAL_USD = 1.0
RUN_ESTIMATE_USD = RUN_TRIALS * PER_TRIAL_USD
# What each stubbed trial really reports, three times what it was estimated at.
TRIAL_ACTUAL_USD = 3.0
# A world whose lens arm is measured at half what the baselines are.
BASELINE_USD = 1.0
LENS_ARM_USD = 0.5
# 2 baselines x 9 trials x $1.00, plus 9 lens trials x $0.50.
DIFFERENTLY_PRICED_ESTIMATE_USD = 22.5
# Runs go G, C, L, G, C, L, ... and a trial is held back when the spend so far plus
# its own estimate passes the ceiling, $22.50 x 1.10 = $24.75. Every trial reports
# $3.00, so after 8 trials $24.00 is spent and the 9th, a lens trial at $0.50,
# lands on $24.50: it runs. After 9, $27.00 is spent and the 10th is held back. A
# run that priced the lens arm like a baseline would hold back the 9th.
TRIALS_UNDER_CEILING = 9


def costly(arm: str, stem: str, number: int):
    return stdout_of(CLEAN_VERDICT, cost=TRIAL_ACTUAL_USD)


class TestEstimateOnly:
    def test_it_writes_one_estimate_file_with_the_totals(self, lens_world):
        measured_world(lens_world, PER_TRIAL_USD)
        deps, _calls = stubbed(lens_world)

        run_lens(lens_world, deps, *LENS_ARGS, ESTIMATE_ONLY, approved=False)

        written = list(lens_world.estimates_dir.iterdir())
        assert len(written) == 1
        document = json.loads(written[0].read_text(encoding="utf-8"))
        assert document["grand_total_usd"] == RUN_ESTIMATE_USD
        assert [lens["lens"] for lens in document["lenses"]] == [LENS]

    def test_it_dispatches_nothing(self, lens_world):
        measured_world(lens_world, PER_TRIAL_USD)
        deps, calls = stubbed(lens_world)

        code = run_lens(lens_world, deps, *LENS_ARGS, ESTIMATE_ONLY, approved=False)

        assert (code, calls) == (0, [])
        assert lens_world.artifacts == []

    def test_it_prints_each_arm_and_where_the_approval_record_goes(
        self, lens_world, capsys
    ):
        measured_world(lens_world, PER_TRIAL_USD)
        deps, _calls = stubbed(lens_world)

        run_lens(lens_world, deps, *LENS_ARGS, ESTIMATE_ONLY, approved=False)

        err = capsys.readouterr().err
        [written] = lens_world.estimates_dir.iterdir()
        approval_path = lens_world.approvals_dir / written.name
        assert f"{LENS} B-generalist: {ARM_TRIALS} trials" in err
        assert "(measured)" in err
        assert f"commit the approval record {approval_path}" in err

    def test_a_run_with_nothing_measured_is_priced_by_the_size_model(
        self, lens_world, capsys
    ):
        deps, _calls = stubbed(lens_world)

        run_lens(lens_world, deps, *LENS_ARGS, ESTIMATE_ONLY, approved=False)

        err = capsys.readouterr().err
        assert f"{LENS} B-generalist: {ARM_TRIALS} trials" in err
        assert "(modelled)" in err

    def test_it_says_why_a_lens_never_run_is_priced_high(self, lens_world, capsys):
        costs = TrialCosts({"another-lens": MeasuredArm(model_of(LENS), 4, 0.7)})
        lens_world.trial_costs_path.write_text(
            render_trial_costs(costs, []), encoding="utf-8"
        )
        deps, _calls = stubbed(lens_world)

        run_lens(lens_world, deps, *LENS_ARGS, ESTIMATE_ONLY, approved=False)

        err = capsys.readouterr().err
        assert f"{LENS} {LENS}: {ARM_TRIALS} trials x $0.7000 (same model)" in err
        assert "same model: the arm has not run yet" in err

    def test_a_damaged_costs_file_exits_2_and_writes_no_estimate(self, lens_world):
        lens_world.trial_costs_path.write_text("{", encoding="utf-8")
        deps, calls = stubbed(lens_world)

        code = run_lens(lens_world, deps, *LENS_ARGS, ESTIMATE_ONLY, approved=False)

        assert (code, calls) == (2, [])
        assert not lens_world.estimates_dir.exists()


def no_record(world: LensWorld, deps) -> None:
    """Nothing approved at all."""


def record_for_an_earlier_estimate(world: LensWorld, deps) -> None:
    """An approval of this run at a price the trial costs have since moved off."""
    approve(world, deps, *LENS_ARGS)
    measured_world(world, PER_TRIAL_USD * 2, lens_usd=PER_TRIAL_USD)


def record_approving_less_than_the_estimate(world: LensWorld, deps) -> None:
    approve(world, deps, *LENS_ARGS, approved_usd=RUN_ESTIMATE_USD - 1)


def record_staged_but_not_committed(world: LensWorld, deps) -> None:
    estimate_id = estimate_hash(world, deps, *LENS_ARGS)
    record = write_record_file(
        world.approvals_dir,
        estimate_id,
        record_document(estimate_id, [LENS], RUN_ESTIMATE_USD),
    )
    init_git_repo(world.root)
    git(world.root, "add", "--", str(record))


def assert_refused(world: LensWorld, deps, calls: list, capsys, phrase: str) -> None:
    """A live run with no further approval exits 2 with `phrase` and a fix on stderr, dispatching nothing."""
    capsys.readouterr()

    code = run_lens(world, deps, *LENS_ARGS, approved=False)

    captured = capsys.readouterr()
    assert (code, calls) == (2, [])
    assert phrase in captured.err
    assert "To fix:" in captured.err
    assert phrase not in captured.out
    assert world.artifacts == []


class TestLiveRunApproval:
    @pytest.mark.parametrize(
        ("setup", "phrase"),
        [
            (no_record, "no approval"),
            (record_for_an_earlier_estimate, "estimate changed"),
            (record_approving_less_than_the_estimate, "over approved USD"),
            (record_staged_but_not_committed, "approval not committed"),
        ],
    )
    def test_a_run_without_a_valid_approval_exits_2_to_stderr_and_dispatches_nothing(
        self, lens_world, capsys, setup, phrase
    ):
        measured_world(lens_world, PER_TRIAL_USD)
        deps, calls = stubbed(lens_world)
        setup(lens_world, deps)

        assert_refused(lens_world, deps, calls, capsys, phrase)

    def test_a_run_with_a_committed_matching_approval_dispatches(self, lens_world):
        measured_world(lens_world, PER_TRIAL_USD)
        deps, calls = stubbed(lens_world)

        code = run_lens(lens_world, deps, *LENS_ARGS)

        assert code == 0
        assert len(calls) == RUN_TRIALS

    def test_a_run_stops_before_the_trial_that_could_pass_the_approved_amount_plus_the_margin(
        self, lens_world, capsys
    ):
        measured_world(lens_world, BASELINE_USD, lens_usd=LENS_ARM_USD)
        deps, calls = stubbed(lens_world, costly)

        code = run_lens(
            lens_world, deps, *LENS_ARGS, approved_usd=DIFFERENTLY_PRICED_ESTIMATE_USD
        )

        written = lens_world.written()
        recorded = sum(
            len(fixture["trials"])
            for arm in written["arms"]
            for fixture in arm["fixtures"]
        )
        stderr = capsys.readouterr().err
        assert code == 1
        assert "spend-ceiling" in stderr
        assert "approved_usd in the approval record and commit it" in stderr
        assert len(calls) == TRIALS_UNDER_CEILING
        assert (written["status"], written["abort_reason"]) == (
            "incomplete",
            "spend-ceiling",
        )
        assert recorded == TRIALS_UNDER_CEILING


class TestOneFigure:
    """--max-cost, the config echo and the progress line price the run as the approval does."""

    # Under the approved estimate, over what the size model alone would say.
    MAX_COST_BELOW_APPROVED_ESTIMATE = RUN_ESTIMATE_USD * 0.75

    def test_max_cost_refuses_on_the_estimate_the_approval_names(
        self, lens_world, capsys
    ):
        measured_world(lens_world, PER_TRIAL_USD)
        deps, calls = stubbed(lens_world)

        code = run_lens(
            lens_world,
            deps,
            *LENS_ARGS,
            "--max-cost",
            str(self.MAX_COST_BELOW_APPROVED_ESTIMATE),
        )

        stderr = capsys.readouterr().err
        assert (code, calls) == (2, [])
        assert f"estimated total {format_usd(RUN_ESTIMATE_USD)}" in stderr

    def test_the_config_echo_and_progress_show_the_estimate_the_approval_names(
        self, lens_world, capsys
    ):
        measured_world(lens_world, PER_TRIAL_USD)
        deps, _calls = stubbed(lens_world)

        run_lens(lens_world, deps, *LENS_ARGS)

        stderr = capsys.readouterr().err
        [estimate_line] = [
            line for line in stderr.splitlines() if line.startswith("Estimate")
        ]
        progress = [line for line in stderr.splitlines() if " spent " in line]
        assert estimate_line.endswith(f"total {format_usd(RUN_ESTIMATE_USD)}")
        assert progress
        assert all(
            line.endswith(f" of {format_usd(RUN_ESTIMATE_USD)}") for line in progress
        )
