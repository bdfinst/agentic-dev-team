"""plugins/dev-team/scripts/lib/tier_ladder.py — the model tier ladder.

Tiers form one ordered ladder. Only an agent whose frontmatter `model:` names
a ladder tier can be escalated; `inherit` and full model IDs stay as declared.
"""

from __future__ import annotations

from dataclasses import dataclass

import agent_frontmatter

HAIKU = "haiku"
SONNET = "sonnet"
OPUS = "opus"

LADDER: tuple[str, ...] = (HAIKU, SONNET, OPUS)


@dataclass(frozen=True)
class AgentModel:
    """The `model:` an agent declares, and whether the ladder can move it."""

    declared: str

    @property
    def escalatable(self) -> bool:
        return self.declared in LADDER


def _rank(tier: str) -> int:
    if tier not in LADDER:
        raise ValueError(f"not a ladder tier: {tier!r}")
    return LADDER.index(tier)


def raise_one(tier: str) -> str:
    """Return the next tier up, or `tier` itself when it is already the top."""
    return LADDER[min(_rank(tier) + 1, len(LADDER) - 1)]


def floor_to(tier: str, floor: str) -> str:
    """Return the higher of `tier` and `floor`; a floor never lowers a tier."""
    return LADDER[max(_rank(tier), _rank(floor))]


def parse_agent_model(agent_markdown: str) -> AgentModel:
    """Read the `model:` value from an agent file's YAML frontmatter.

    Raises ValueError when there is no frontmatter block or no `model:` line.
    """
    declared = agent_frontmatter.read_model(agent_markdown)
    if declared is None:
        raise ValueError("agent file has no frontmatter model")
    return AgentModel(declared)
