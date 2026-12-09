"""One side of the A/B comparison: the model and effort a trial runs with."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

BASELINE_LABEL = "baseline"
CANDIDATE_LABEL = "candidate"


@dataclass(frozen=True)
class Arm:
    """The single definition of an arm. Trial configuration and the artifact derive from it.

    Every arm of a run shares one tool profile, which belongs to the run plan, so
    that arms differ only in model, effort and system prompt.

    An empty `system_prompt` means the agent file's prompt; the plan fills it and
    `prompt_source` (where the prompt came from) in with `with_default_prompt`.
    """

    label: str
    model: str
    effort: str
    system_prompt: str = ""
    prompt_source: str = ""

    def with_default_prompt(self, system_prompt: str, prompt_source: str) -> Arm:
        """This arm, with the given prompt unless it already carries its own."""
        if self.system_prompt:
            return self
        return dataclasses.replace(
            self, system_prompt=system_prompt, prompt_source=prompt_source
        )
