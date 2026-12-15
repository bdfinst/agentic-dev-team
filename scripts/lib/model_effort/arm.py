"""One side of the A/B comparison: the model and effort a trial runs with."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

BASELINE_LABEL = "baseline"
CANDIDATE_LABEL = "candidate"


@dataclass(frozen=True)
class SystemPrompt:
    """A system prompt and the repo-relative path it was read from."""

    text: str
    source: str


@dataclass(frozen=True)
class Arm:
    """The single definition of an arm. Trial configuration and the artifact derive from it.

    Every arm of a run shares one tool profile, which belongs to the run plan, so
    that arms differ only in model, effort and system prompt.

    A `prompt` of `None` is unset. An arm built for a run always has one, from
    `AgentSpec.arm`; a plan, an estimate and `build_argv` refuse an arm without.

    `case_prompts` gives some cases their own system prompt, as `(stem, prompt)`
    pairs: an arm whose prompt depends on the case under review (the vet arm,
    #2664). A trial runs `for_case(stem)`.
    """

    label: str
    model: str
    effort: str
    prompt: SystemPrompt | None = None
    case_prompts: tuple[tuple[str, SystemPrompt], ...] = ()

    def for_case(self, stem: str) -> Arm:
        """This arm as it runs on case `stem`: that case's own prompt, if it has one."""
        if not self.case_prompts:
            return self
        own = dict(self.case_prompts).get(stem, self.prompt)
        return dataclasses.replace(self, prompt=own, case_prompts=())

    def require_prompt(self) -> SystemPrompt:
        """The arm's prompt.

        Raises:
            ValueError: the arm has no prompt.
        """
        if self.prompt is None:
            raise ValueError(
                f"arm {self.label!r} has no system prompt: build it with `AgentSpec.arm`"
            )
        return self.prompt
