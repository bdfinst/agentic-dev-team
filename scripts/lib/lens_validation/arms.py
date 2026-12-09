"""The three arms of a lens validation run, and the grading every arm shares.

B-generalist and B-correctness are the baselines. Both run on correctness-review's
model and effort, so a lens is compared against a baseline of equal strength. The
lens arm runs on the lens's own model and effort. Every arm is graded by the lens
case's `finding_ids` constraints, so a baseline finding in its own words matches
when it meets them.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence
from pathlib import Path

from model_effort import external
from model_effort.agent_file import load_agent_file
from model_effort.agent_spec import AgentSpec, build_agent_spec
from model_effort.arm import Arm
from model_effort.errors import UsageError
from model_effort.grader_config import entry_grader
from model_effort.paths import KNOWLEDGE_DIR, REPO_ROOT, EvalPaths

GENERALIST_LABEL = "B-generalist"
CORRECTNESS_LABEL = "B-correctness"
# The agent whose model, effort and prompt the correctness baseline takes.
BASELINE_AGENT = "correctness-review"
GENERALIST_PROMPT_PATH = (
    REPO_ROOT / "evals" / "lens-validation" / "baseline-generalist.md"
)
# The output shape every review agent emits; the generalist prompt ends with it.
OUTPUT_CONTRACT_PATH = KNOWLEDGE_DIR / "review-agent-output-contract.md"
GRADER = "finding_ids"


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


def lens_roster(agents_dir: Path | None = None) -> tuple[tuple[str, str], ...]:
    """Every lens the selector can return, as `(name, tag)`."""
    selector = external.select_lenses()
    if agents_dir is None:
        return selector.validation_roster()
    return selector.validation_roster(agents_dir)


def build_arms(lens: str, paths: EvalPaths | None = None) -> tuple[Arm, Arm, Arm]:
    """The B-generalist, B-correctness and lens arms for `lens`, in that order.

    Raises:
        UnknownLensError: `lens` is not in the validation roster.
        AgentFrontmatterError: an agent file has no usable `model:` or `effort:`.
    """
    paths = paths or EvalPaths.default()
    _require_known(lens, [name for name, _tag in lens_roster(paths.agents_dir)])
    correctness = _agent_spec(BASELINE_AGENT, paths)
    lens_spec = _agent_spec(lens, paths)
    return (
        _generalist_spec(correctness).arm(
            GENERALIST_LABEL, correctness.model, correctness.effort
        ),
        correctness.arm(CORRECTNESS_LABEL, correctness.model, correctness.effort),
        lens_spec.arm(lens, lens_spec.model, lens_spec.effort),
    )


def grading_spec(lens: str, expected_entry: dict) -> dict:
    """The `finding_ids` block every arm is graded by, for one case of `lens`.

    A baseline arm is not an agent with an entry of its own, so it takes the
    lens's block.

    Raises:
        UsageError: the entry has no block for `lens`, or the block is not graded
            by `finding_ids`.
    """
    block = expected_entry.get("agents", {}).get(lens)
    if block is None:
        raise UsageError(
            f"case {expected_entry.get('fixture')!r} has no expected block for lens {lens!r}"
        )
    if entry_grader(block) != GRADER:
        raise UsageError(
            f"case {expected_entry.get('fixture')!r}: lens {lens!r} is graded by "
            f"{entry_grader(block)!r}; a lens validation case needs `{GRADER}`"
        )
    return block


def _require_known(lens: str, names: list[str]) -> None:
    if lens not in names:
        nearest_first = difflib.get_close_matches(lens, names, n=len(names), cutoff=0)
        raise UnknownLensError(lens, nearest_first)


def _agent_spec(agent: str, paths: EvalPaths) -> AgentSpec:
    return build_agent_spec(agent, load_agent_file(agent, paths.agents_dir))


def _generalist_spec(correctness: AgentSpec) -> AgentSpec:
    """The generalist prompt with the output contract appended, on correctness-review's model and effort."""
    instruction = GENERALIST_PROMPT_PATH.read_text(encoding="utf-8").rstrip()
    contract = OUTPUT_CONTRACT_PATH.read_text(encoding="utf-8")
    return AgentSpec(
        model=correctness.model,
        effort=correctness.effort,
        system_prompt=f"{instruction}\n\n{contract}",
        prompt_source=GENERALIST_PROMPT_PATH,
    )
