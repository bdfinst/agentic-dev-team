"""Estimate what a run will cost before it starts.

The estimate models the text the agent is given and an allowance per trial for
everything else it is billed for. It ignores effort. Its constants are fitted to
the costs the committed run artifacts in `evals/model-effort/runs/` reported:
tests/scripts/model_effort/test_estimate_calibration.py checks that every arm
there cost no more than its estimate and no less than a twenty-second of it,
except for agents that answer in a few hundred tokens, which get a looser ceiling. An
agent with short answers lands furthest below its estimate.

Pure functions: the pricing table is a parameter and the only file access is
measuring fixture sizes.
"""

from __future__ import annotations

import dataclasses
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from . import external, invocation
from .arm import Arm
from .cost import total_cost_usd
from .errors import UsageError
from .fixtures import ResolvedFixture
from .rubric_file import Judge
from .rubric_judge import JUDGE_SYSTEM_PROMPT, fixture_material
from .run_types import TrialKey

if TYPE_CHECKING:
    from .outcome import TrialResult

# A common rule of thumb for English prose and source code.
CHARS_PER_TOKEN = 4
# A trial with tools re-sends its growing context on every turn. The recorded
# read-only probe (tests/scripts/fixtures/model_effort_ab/pass-readonly.jsonl)
# took 3 model turns (two Read tool calls, then the answer), so input is
# counted 3 times.
TOOL_TURN_MULTIPLIER = 3
# Output tokens one trial is billed for, fitted to the committed runs' reported
# costs. Far more than a findings JSON: it also covers thinking and the harness's
# own context (its system prompt and tool definitions, cached or not), which the
# input count leaves out. Fitted as output because the per-model spread of the
# reported costs follows the output rate better than the input rate. The lowest
# estimate, the opus/high baseline arm of codebase-recon, which explores a whole
# repository, sits only about 3% above its arm's cost. The CLI sandbox denied
# tool calls in nearly every trial of that run, so re-fit once that gap closes.
# After editing this constant, the others above or the pricing file, re-run
# tests/scripts/model_effort/test_estimate_calibration.py.
OUTPUT_TOKENS_PER_TRIAL = 38_000
# The size of the answer a rubric judge reads, in tokens: a findings JSON.
ANSWER_TOKENS_FOR_JUDGE = 2000
TOKENS_PER_RATE_UNIT = 1_000_000
# Output tokens one rubric judgement is assumed to write: a verdict and a reason per criterion.
JUDGE_OUTPUT_TOKENS_PER_TRIAL = 800
PRICING_FILE_HINT = "plugins/dev-team/knowledge/model-pricing.json"


@dataclass(frozen=True)
class RunEstimate:
    """Estimated dollars per arm label, in arm order, and the trials each arm plans in total.

    `total_trials_per_arm` is fixtures times `--trials`: every trial one arm runs.
    """

    by_arm: tuple[tuple[str, float], ...]
    total_trials_per_arm: int
    # The rubric judge's estimated dollars over every trial of every arm; 0.0 without a judge.
    judge_usd: float = 0.0
    # How many arms share the judge estimate, to price one judgement.
    arm_count: int = 2
    # Trials an arm plans when that differs from `total_trials_per_arm`: arms that run different fixtures.
    trials_by_arm: tuple[tuple[str, int], ...] = ()

    @property
    def estimated_total_usd(self) -> float:
        return total_cost_usd(
            [*(cost_usd for _, cost_usd in self.by_arm), self.judge_usd]
        )

    def priced_per_trial(
        self, per_trial_usd_by_arm: Mapping[str, float]
    ) -> RunEstimate:
        """This estimate with each arm's cost taken as its per-trial cost times the trials it plans."""
        planned = dict(self.trials_by_arm)
        return dataclasses.replace(
            self,
            by_arm=tuple(
                (
                    label,
                    per_trial_usd_by_arm[label]
                    * planned.get(label, self.total_trials_per_arm),
                )
                for label, _ in self.by_arm
            ),
        )

    def cost_usd_for_arm(self, label: str) -> float:
        return dict(self.by_arm)[label]

    def per_trial_usd(self, label: str) -> float:
        """The arm's estimate averaged over its planned trials."""
        planned = dict(self.trials_by_arm).get(label, self.total_trials_per_arm)
        return self.cost_usd_for_arm(label) / planned

    def charged_usd(self, label: str, result: TrialResult) -> float:
        """What a trial counts for toward the spend limit and the artifact's unreported-trials estimate.

        Its reported cost, or the arm's per-trial estimate when the stream reported none.
        """
        return (
            result.reported_cost_usd
            if result.cost_reported
            else self.per_trial_usd(label)
        )

    def per_judgement_usd(self) -> float:
        """The judge estimate averaged over every planned judgement."""
        return self.judge_usd / (self.total_trials_per_arm * self.arm_count)

    def charged_judge_usd(self, result: TrialResult) -> float:
        """What a trial's judgement counts for, by `charged_usd`'s rule.

        Its reported cost, or the per-judgement estimate when a judge ran and
        reported none; 0.0 when no judge ran.
        """
        if result.judge_cost_usd is not None:
            return result.judge_cost_usd
        return self.per_judgement_usd() if result.judged else 0.0

    def total_charged_usd(self, label: str, result: TrialResult) -> float:
        """The trial and its judgement together: what the spend limit counts."""
        return self.charged_usd(label, result) + self.charged_judge_usd(result)


def fixture_size_bytes(path: Path) -> int:
    """Return a file's size, or the summed size of every file under a directory."""
    if path.is_dir():
        return sum(child.stat().st_size for child in path.rglob("*") if child.is_file())
    return path.stat().st_size


def estimate_run(
    arms: Sequence[Arm],
    fixtures: Sequence[ResolvedFixture],
    trials_per_fixture: int,
    pricing_table: dict,
    judge: Judge | None = None,
    judge_sees_changes: bool = False,
    arm_fixtures: Mapping[str, Sequence[ResolvedFixture]] | None = None,
    completed: Collection[TrialKey] = (),
) -> RunEstimate:
    """Estimate each arm's cost: (input + output allowance) priced, times fixtures times trials.

    An arm's input is sized from its own system prompt. With `arm_fixtures`, an
    arm runs the fixtures listed under its label instead of all of `fixtures`.
    With `completed`, a run that finishes an earlier one, only the trials still to
    run are priced: each arm's cost is prorated over them.

    With a rubric `judge`, also estimate one judgement per trial of every arm;
    `judge_sees_changes` (a sandboxed agent) adds an answer-sized allowance for
    the diff of what the trial changed.

    Raises:
        UsageError: an arm's or the judge's model has no rate in `pricing_table`.
        ValueError: an arm has no system prompt.
    """
    rates = _rates_by_arm(arms, pricing_table)
    fixtures_of = {
        arm.label: (arm_fixtures or {}).get(arm.label, fixtures) for arm in arms
    }
    remaining = _remaining_trials(fixtures_of, trials_per_fixture, completed)
    return RunEstimate(
        by_arm=tuple(
            (
                arm.label,
                _estimated_arm_cost_usd(
                    arm,
                    rates[arm.label],
                    fixtures_of[arm.label],
                    trials_per_fixture,
                    remaining[arm.label],
                ),
            )
            for arm in arms
        ),
        total_trials_per_arm=len(fixtures) * trials_per_fixture,
        trials_by_arm=tuple(remaining.items()) if arm_fixtures or completed else (),
        arm_count=len(arms),
        judge_usd=(
            _judge_cost_usd(judge, fixtures, pricing_table, judge_sees_changes)
            * trials_per_fixture
            * len(arms)
            if judge is not None
            else 0.0
        ),
    )


def require_rates(
    arms: Sequence[Arm], judge: Judge | None, pricing_table: dict
) -> None:
    """Refuse a run whose arms or judge have no rate, before anything is prepared for it.

    Raises:
        UsageError: an arm's or the judge's model has no rate in `pricing_table`.
    """
    _rates_by_arm(arms, pricing_table)
    if judge is not None:
        _judge_rate(judge, pricing_table)


def _judge_rate(judge: Judge, pricing_table: dict) -> dict:
    rate = external.pricing().rate(pricing_table, judge.model)
    if rate is None:
        raise UsageError(
            f"no price for the rubric judge model {judge.model!r}: add it to "
            f"{PRICING_FILE_HINT}, because the cost estimate and spend limit need a rate"
        )
    return rate


def _judge_cost_usd(
    judge: Judge,
    fixtures: Sequence[ResolvedFixture],
    pricing_table: dict,
    sees_changes: bool = False,
) -> float:
    """One judgement on each fixture: rubric, points, task, material and an answer-sized
    allowance in (twice, when the judge also sees the trial's changes); verdicts out."""
    rate = _judge_rate(judge, pricing_table)
    answer_chars = (
        ANSWER_TOKENS_FOR_JUDGE * CHARS_PER_TOKEN * (2 if sees_changes else 1)
    )
    total = 0.0
    for fixture in fixtures:
        input_chars = (
            len(JUDGE_SYSTEM_PROMPT)
            + len(judge.rubric_text)
            + sum(len(point_id) + len(text) for point_id, text in fixture.rubric_points)
            + len(invocation.fixture_prompt(fixture.path, fixture.task))
            + len(fixture_material(fixture.path))
            + answer_chars
        )
        total += (
            input_chars / CHARS_PER_TOKEN * rate["input"]
            + JUDGE_OUTPUT_TOKENS_PER_TRIAL * rate["output"]
        ) / TOKENS_PER_RATE_UNIT
    return total


def _rates_by_arm(arms: Sequence[Arm], pricing_table: dict) -> dict[str, dict]:
    rates = {
        arm.label: external.pricing().rate(pricing_table, arm.model) for arm in arms
    }
    unpriced = [arm for arm in arms if rates[arm.label] is None]
    if unpriced:
        named = ", ".join(f"{arm.model!r} ({arm.label} arm)" for arm in unpriced)
        raise UsageError(
            f"no price for model {named}: add it to {PRICING_FILE_HINT} "
            "or choose a priced model, because the cost estimate and spend limit need a rate"
        )
    return rates


def _arm_input_tokens(arm: Arm, fixtures: Sequence[ResolvedFixture]) -> float:
    """Input tokens one trial of `arm` on each fixture is assumed to send, summed."""
    prompt = arm.require_prompt().text
    return sum(_input_tokens(prompt, fixture) for fixture in fixtures)


def _input_tokens(system_prompt: str, fixture: ResolvedFixture) -> float:
    """Input tokens one trial on `fixture` is assumed to send, all turns included."""
    chars = (
        len(system_prompt)
        + fixture_size_bytes(fixture.path)
        + len(invocation.fixture_prompt(fixture.path, fixture.task))
    )
    return chars / CHARS_PER_TOKEN * TOOL_TURN_MULTIPLIER


def _remaining_trials(
    fixtures_of: Mapping[str, Sequence[ResolvedFixture]],
    trials_per_fixture: int,
    completed: Collection[TrialKey],
) -> dict[str, int]:
    """Each arm's planned trials that are not in `completed`."""
    stems_of = {
        label: {fixture.stem for fixture in fixtures}
        for label, fixtures in fixtures_of.items()
    }
    done = Counter(
        label
        for label, stem, number in completed
        if stem in stems_of.get(label, ()) and 1 <= number <= trials_per_fixture
    )
    return {
        label: len(cases) * trials_per_fixture - done[label]
        for label, cases in fixtures_of.items()
    }


def _estimated_arm_cost_usd(
    arm: Arm,
    rate: dict,
    fixtures: Sequence[ResolvedFixture],
    trials_per_fixture: int,
    remaining: int,
) -> float:
    """The arm's cost over every planned trial, prorated to `remaining` when some are done."""
    planned = len(fixtures) * trials_per_fixture
    cost = _arm_cost_usd(
        rate, _arm_input_tokens(arm, fixtures), len(fixtures), trials_per_fixture
    )
    return cost if remaining == planned else cost * remaining / planned


def _arm_cost_usd(
    rate: dict, input_tokens: float, fixture_count: int, trials_per_fixture: int
) -> float:
    """`input_tokens` is summed over fixtures; the output allowance is per fixture."""
    output_tokens = OUTPUT_TOKENS_PER_TRIAL * fixture_count
    cost_per_round_usd = (
        input_tokens * rate["input"] + output_tokens * rate["output"]
    ) / TOKENS_PER_RATE_UNIT
    return cost_per_round_usd * trials_per_fixture
