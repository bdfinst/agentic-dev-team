"""An agent's baseline model, effort and system prompt, from its loaded file."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .agent_file import AgentFile, AgentFrontmatterError
from .arm import BASELINE_LABEL, Arm, SystemPrompt
from .paths import relative_to_repo


@dataclass(frozen=True)
class AgentSpec:
    model: str
    effort: str
    system_prompt: str
    prompt_source: Path

    def arm(self, label: str, model: str, effort: str) -> Arm:
        """An arm on `model` and `effort` that runs this agent's system prompt."""
        return Arm(
            label,
            model,
            effort,
            SystemPrompt(self.system_prompt, relative_to_repo(self.prompt_source)),
        )

    def baseline_arm(self) -> Arm:
        """The baseline arm: the agent's own model, effort and prompt."""
        return self.arm(BASELINE_LABEL, self.model, self.effort)


def build_agent_spec(agent: str, agent_file: AgentFile) -> AgentSpec:
    """Return the frontmatter `model:`/`effort:` with the file body as the system prompt.

    Raises:
        AgentFrontmatterError: `model:` or `effort:` is missing or blank.
    """
    return AgentSpec(
        model=_required_text(agent, agent_file, "model"),
        effort=_required_text(agent, agent_file, "effort"),
        system_prompt=agent_file.body,
        prompt_source=agent_file.path,
    )


def _required_text(agent: str, agent_file: AgentFile, key: str) -> str:
    value = agent_file.frontmatter.get(key)
    if not isinstance(value, str) or not value.strip():
        raise AgentFrontmatterError(
            f"agent {agent!r} ({agent_file.path}) has no `{key}:` in its frontmatter, "
            "so the baseline arm is undefined"
        )
    return value.strip()
