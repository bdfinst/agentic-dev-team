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

    A `system_prompt` of `None` is unset: the plan fills it, and `prompt_source`
    (where the prompt came from), from the agent file with `with_default_prompt`.
    An empty string is a prompt, not an unset one.
    """

    label: str
    model: str
    effort: str
    system_prompt: str | None = None
    prompt_source: str | None = None

    def with_default_prompt(self, system_prompt: str, prompt_source: str) -> Arm:
        """This arm, with the given prompt and source for each field it leaves unset."""
        return dataclasses.replace(
            self,
            system_prompt=system_prompt
            if self.system_prompt is None
            else self.system_prompt,
            prompt_source=prompt_source
            if self.prompt_source is None
            else self.prompt_source,
        )
