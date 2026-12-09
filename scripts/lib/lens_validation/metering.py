"""Read what each agent type cost per metered session from `cost-metering.jsonl`.

The meter appends a cumulative snapshot of a session after each of its turns, so
a session's final row, the last one written for its transcript, is its total. A
row has no dispatch count: the mean is per metered session in which the agent ran,
which overstates one dispatch when a session dispatched the agent more than once.
An estimate built from it errs high, never low.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from model_effort.paths import REPO_ROOT

DEFAULT_METERING_PATH = REPO_ROOT / ".claude" / "metrics" / "cost-metering.jsonl"
# The metering key of a plugin agent: its name behind the plugin's.
PLUGIN_AGENT_PREFIX = "dev-team:"


@dataclass(frozen=True)
class AgentMeter:
    """An agent type's mean cost and wall-clock over the sessions that ran it.

    `wall_s` is `None` when no session measured it: rows written before the meter
    recorded timing carry none.
    """

    cost_usd: float
    wall_s: float | None
    sessions: int


@dataclass(frozen=True)
class Metering:
    """Mean cost and wall-clock per agent type, as the meter keys them (`dev-team:<agent>`)."""

    by_agent_type: Mapping[str, AgentMeter]

    def for_agent(self, agent: str) -> AgentMeter | None:
        """The meter of plugin agent `agent`, or `None` when no session ran it."""
        return self.by_agent_type.get(f"{PLUGIN_AGENT_PREFIX}{agent}")


def read_metering(path: Path) -> Metering:
    """The mean per agent type over the final row of each session in `path`.

    A missing or unreadable file, a line that is not a JSON object and a row
    without `by_agent_type` give no meters: the estimate falls back to its size
    model for every agent they leave out.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return Metering({})
    return _mean_by_agent_type(_final_row_per_session(text))


def _final_row_per_session(text: str) -> list[dict]:
    final: dict[str, dict] = {}
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and isinstance(row.get("by_agent_type"), dict):
            final[str(row.get("transcript"))] = row
    return list(final.values())


def _mean_by_agent_type(rows: list[dict]) -> Metering:
    costs: dict[str, list[float]] = {}
    walls: dict[str, list[float]] = {}
    for row in rows:
        for agent_type, entry in row["by_agent_type"].items():
            cost = _number(entry, "cost_usd")
            if cost is not None:
                costs.setdefault(agent_type, []).append(cost)
        timing = row.get("timing_by_agent_type")
        for agent_type, entry in (timing if isinstance(timing, dict) else {}).items():
            wall = _number(entry, "wall_s")
            if wall is not None:
                walls.setdefault(agent_type, []).append(wall)
    return Metering(
        {
            agent_type: AgentMeter(
                cost_usd=_mean(sample),
                wall_s=_mean(walls[agent_type]) if agent_type in walls else None,
                sessions=len(sample),
            )
            for agent_type, sample in costs.items()
        }
    )


def _number(entry: object, key: str) -> float | None:
    value = entry.get(key) if isinstance(entry, dict) else None
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    return float(value) if ok else None


def _mean(sample: list[float]) -> float:
    return sum(sample) / len(sample)
