"""Drive `lens_validation_run.main` over a stub model: canned replies, a log of the calls, and readers of the artifact."""

from __future__ import annotations

import dataclasses
import signal
from collections.abc import Callable

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_validation_run
from ab_constants import SONNET_MODEL_ID, TRIAL_COST
from ab_results import TIMED_OUT_RECORD
from ab_signals import signal_own_thread
from ab_stub_claude import verdict_call
from lens_approval import GENEROUS_APPROVAL_USD, approve
from lens_artifacts import CORRECTNESS, GENERALIST
from lens_world import FINDING_CASES, LENS, OUTSIDE_CASE, LensWorld
from model_effort import process_record
from model_effort.deps import Deps

TRIALS = 3
ARMS = (GENERALIST, CORRECTNESS, LENS)
# What a stubbed trial reports it cost.
PER_TRIAL_USD = TRIAL_COST
# Trials of the lens's first case (in run order) across every arm.
TRIALS_ON_ONE_CASE = len(ARMS) * TRIALS

RACE_VERDICT = {
    "status": "fail",
    "issues": [
        {
            "severity": "error",
            "file": "counter.py",
            "line": 3,
            "message": "A race: two threads update the total without a lock.",
        }
    ],
    "summary": "One defect.",
}
ASSERT_VERDICT = {
    "status": "fail",
    "issues": [
        {
            "severity": "warning",
            "file": "t.py",
            "line": 1,
            "message": "The assert checks nothing.",
        }
    ],
    "summary": "One defect.",
}
CLEAN_VERDICT = {"status": "pass", "issues": [], "summary": "Nothing to report."}


def stdout_of(
    verdict: dict, cost: float = PER_TRIAL_USD
) -> process_record.TrialProcessRecord:
    return process_record.TrialProcessRecord(
        exit_code=0,
        stdout=verdict_call(verdict, SONNET_MODEL_ID, cost=cost)["stdout"],
        stderr="",
        timed_out=False,
    )


def reply_by_case(
    arm: str, stem: str, number: int
) -> process_record.TrialProcessRecord:
    """What a model that finds every planted defect says, whichever arm runs."""
    if stem in FINDING_CASES:
        return stdout_of(RACE_VERDICT)
    if stem == OUTSIDE_CASE:
        return stdout_of(ASSERT_VERDICT)
    return stdout_of(CLEAN_VERDICT)


Reply = Callable[[str, str, int], process_record.TrialProcessRecord]


def stubbed(world: LensWorld, reply: Reply = reply_by_case):
    """Deps whose trials run no process; each is logged as `(arm label, case stem)`.

    `reply(arm, stem, n)` answers the nth trial of that arm on that case (1-based).
    """
    calls: list[tuple[str, str]] = []

    # double-waiver: B1 — run_trial spawns the claude subprocess
    def canned_trial(fixture_path, config, _timeout):
        key = (config.arm.label, fixture_path.stem)
        calls.append(key)
        return reply(*key, calls.count(key))

    return dataclasses.replace(world.deps, run_trial=canned_trial), calls


# Scales every rate so a run's estimate is near zero and a test can set a small --max-cost.
NEGLIGIBLE_RATE_FACTOR = 1e-6


def with_negligible_estimates(deps: Deps) -> Deps:
    """`deps` with a price list whose rates are so low that no estimate matters."""
    table = deps.pricing_table
    return dataclasses.replace(
        deps,
        pricing_table={
            **table,
            "models": {
                model: {
                    **rate,
                    "input": rate["input"] * NEGLIGIBLE_RATE_FACTOR,
                    "output": rate["output"] * NEGLIGIBLE_RATE_FACTOR,
                }
                for model, rate in table["models"].items()
            },
        },
    )


def run_lens(
    world: LensWorld,
    deps: Deps,
    *args: str,
    claude_bin: str = "unused-claude",
    yes: bool = True,
    approved: bool = True,
    approved_usd: float | None = None,
) -> int:
    """Run the CLI over `world`.

    Unless `approved` is False, a committed approval comes first: of
    `GENEROUS_APPROVAL_USD`, or of `approved_usd` for a test of the amount.
    """
    if approved:
        approve(
            world,
            deps,
            *args,
            approved_usd=(
                GENEROUS_APPROVAL_USD if approved_usd is None else approved_usd
            ),
        )
    elif approved_usd is not None:
        raise ValueError("approved_usd has no meaning for a run that is not approved")
    argv = [
        *args,
        *(["--yes"] if yes else []),
        "--claude-bin",
        claude_bin,
        *world.path_flags,
    ]
    return lens_validation_run.main(argv, deps=deps)


def arm_blocks(written: dict) -> dict[str, dict]:
    return {arm["label"]: arm for arm in written["arms"]}


def trials_by_case(arm: dict) -> dict[str, list[dict]]:
    return {fixture["stem"]: fixture["trials"] for fixture in arm["fixtures"]}


def trial_outcomes(written: dict, arm: str, case: str) -> list[str]:
    return [
        trial["outcome"] for trial in trials_by_case(arm_blocks(written)[arm])[case]
    ]


def interrupted_after(trials: int, reply: Reply = reply_by_case) -> Reply:
    """A reply that sends SIGTERM while the `trials`th trial runs."""
    ran: list[None] = []

    def reply_then_terminate(arm: str, stem: str, number: int):
        ran.append(None)
        if len(ran) == trials:
            signal_own_thread(signal.SIGTERM)
        return reply(arm, stem, number)

    return reply_then_terminate


def timing_out(key: tuple[str, str, int], reply: Reply = reply_by_case) -> Reply:
    return lambda *k: TIMED_OUT_RECORD if k == key else reply(*k)
