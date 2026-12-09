"""The three arms of a lens validation run, and the grading every arm shares.

B-generalist and B-correctness are the baselines. Both run on correctness-review's
model and effort, so a lens is compared against a baseline of equal strength. The
lens arm runs on the lens's own model and effort. Every arm is graded by the lens
case's `finding_ids` constraints (see `case_grading`), so a baseline finding in its
own words matches when it meets them.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from model_effort import external
from model_effort.agent_spec import AgentSpec
from model_effort.arm import Arm
from model_effort.errors import UsageError
from model_effort.grader_config import DEFAULT_GRADING
from model_effort.paths import KNOWLEDGE_DIR, REPO_ROOT, EvalPaths
from model_effort.plan import load_agent
from model_effort.tools import ToolProfile

GENERALIST_LABEL = "B-generalist"
CORRECTNESS_LABEL = "B-correctness"
BASELINE_LABELS = frozenset({GENERALIST_LABEL, CORRECTNESS_LABEL})
# The agent whose model, effort and prompt the correctness baseline takes.
BASELINE_AGENT = "correctness-review"
GENERALIST_PROMPT_PATH = (
    REPO_ROOT / "evals" / "lens-validation" / "baseline-generalist.md"
)
# The output shape every review agent emits; the generalist prompt ends with it.
OUTPUT_CONTRACT_PATH = KNOWLEDGE_DIR / "review-agent-output-contract.md"


class UnknownLensError(UsageError):
    """The lens is not one the selector can return.

    `valid_names` lists every valid lens, the nearest match to the request first.
    """

    def __init__(self, lens: str, valid_names: Sequence[str]) -> None:
        self.valid_names = tuple(valid_names)
        super().__init__(
            f"unknown lens {lens!r}. Valid lenses, nearest match first: "
            f"{', '.join(self.valid_names)}"
        )


def is_correctness_baseline(lens: str) -> bool:
    """Whether `lens` is `correctness-review`, so it is B-correctness and not compared against it."""
    return lens == BASELINE_AGENT


def lens_roster(agents_dir: Path | None = None) -> tuple[tuple[str, str], ...]:
    """Every lens the selector can return, as `(name, tag)`."""
    selector = external.select_lenses()
    if agents_dir is None:
        return selector.validation_roster()
    return selector.validation_roster(agents_dir)


@dataclass(frozen=True)
class LensArms:
    """The arms of one lens run, with what loading the lens file and the roster gave.

    `profile` is the lens's tool profile and `roster` the name of every lens the
    selector can return, read once.
    """

    generalist: Arm
    correctness: Arm
    lens_arm: Arm
    profile: ToolProfile
    roster: tuple[str, ...]

    @property
    def arms(self) -> tuple[Arm, Arm, Arm]:
        """B-generalist, B-correctness and the lens, in that order."""
        return self.generalist, self.correctness, self.lens_arm

    @property
    def lens_is_correctness_baseline(self) -> bool:
        """Whether the lens is `correctness-review`, so its arm is B-correctness, run once."""
        return is_correctness_baseline(self.lens_arm.label)


def build_arms(lens: str, paths: EvalPaths | None = None) -> LensArms:
    """The B-generalist, B-correctness and lens arms for `lens`.

    Raises:
        UnknownLensError: `lens` is not in the validation roster.
        UsageError: `lens` carries a baseline arm's label, an agent file is
            missing, unreadable or has no usable `model:` or `effort:`, or a
            baseline prompt file cannot be read.
    """
    paths = paths or EvalPaths.default()
    roster = tuple(name for name, _tag in lens_roster(paths.agents_dir))
    _require_known(lens, roster)
    if lens in BASELINE_LABELS:
        raise UsageError(
            f"lens {lens!r} has the label of a baseline arm: rename the lens agent"
        )
    lens_spec, profile = load_agent(lens, paths.agents_dir, DEFAULT_GRADING)
    correctness = (
        lens_spec
        if lens == BASELINE_AGENT
        else load_agent(BASELINE_AGENT, paths.agents_dir, DEFAULT_GRADING)[0]
    )
    return LensArms(
        generalist=_generalist_spec(correctness).arm(
            GENERALIST_LABEL, correctness.model, correctness.effort
        ),
        correctness=correctness.arm(
            CORRECTNESS_LABEL, correctness.model, correctness.effort
        ),
        lens_arm=lens_spec.arm(lens, lens_spec.model, lens_spec.effort),
        profile=profile,
        roster=roster,
    )


def _require_known(lens: str, names: Sequence[str]) -> None:
    if lens not in names:
        nearest_first = difflib.get_close_matches(lens, names, n=len(names), cutoff=0)
        raise UnknownLensError(lens, nearest_first)


def _generalist_spec(correctness: AgentSpec) -> AgentSpec:
    """The generalist prompt with the output contract appended, on correctness-review's model and effort."""
    try:
        instruction = GENERALIST_PROMPT_PATH.read_text(encoding="utf-8").rstrip()
        contract = OUTPUT_CONTRACT_PATH.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(
            f"cannot read the baseline prompt or the output contract: {error}"
        ) from error
    return AgentSpec(
        model=correctness.model,
        effort=correctness.effort,
        system_prompt=f"{instruction}\n\n{contract}",
        prompt_source=GENERALIST_PROMPT_PATH,
    )
