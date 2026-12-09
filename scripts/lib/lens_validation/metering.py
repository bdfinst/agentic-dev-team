"""Read what each agent type cost per dispatch from `cost-metering.jsonl`.

The meter appends a cumulative snapshot of a session after each of its turns, so
a session's final row, the last one written for its transcript, is its total. A
row's `by_agent_type` entry is the agent's whole-session cost: without a count of
the dispatches behind it, it is not the cost of one dispatch, and the reader gives
no meter for it. An entry that carries a positive integer `dispatches` count gives
a per-dispatch cost, the pooled `cost_usd / dispatches` over the sessions that have
one. No row records a count today, so every agent is unmetered until the meter does.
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
# The `by_agent_type` field that counts the dispatches behind an agent's session cost.
DISPATCHES_KEY = "dispatches"


@dataclass(frozen=True)
class AgentMeter:
    """An agent type's cost and wall-clock per dispatch, pooled over the sessions that counted them.

    `per_dispatch_wall_s` is `None` when no counted session measured it: rows
    written before the meter recorded timing carry none.
    """

    per_dispatch_usd: float
    per_dispatch_wall_s: float | None
    dispatches: int
    sessions: int


@dataclass(frozen=True)
class Metering:
    """Cost and wall-clock per dispatch by agent type, as the meter keys them (`dev-team:<agent>`)."""

    by_agent_type: Mapping[str, AgentMeter]

    def for_agent(self, agent: str) -> AgentMeter | None:
        """The meter of plugin agent `agent`, or `None` when no session counted its dispatches."""
        return self.by_agent_type.get(f"{PLUGIN_AGENT_PREFIX}{agent}")


def read_metering(path: Path) -> Metering:
    """The per-dispatch cost per agent type, pooled over the final row of each session in `path`.

    A missing or unreadable file, a line that is not a JSON object, a row with no
    `transcript` or no `by_agent_type`, and an agent entry with no usable cost or
    no positive integer `dispatches` give no meter: the estimate falls back to its
    size model for every agent they leave out.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return Metering({})
    return _pool_by_agent_type(_final_row_per_session(text))


def _final_row_per_session(text: str) -> list[dict]:
    final: dict[str, dict] = {}
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (
            isinstance(row, dict)
            and isinstance(row.get("transcript"), str)
            and isinstance(row.get("by_agent_type"), dict)
        ):
            final[row["transcript"]] = row
    return list(final.values())


@dataclass
class _Pool:
    """What the counted sessions of one agent type add up to."""

    usd: float = 0.0
    dispatches: int = 0
    sessions: int = 0
    wall_s: float = 0.0
    timed_dispatches: int = 0


def _pool_by_agent_type(rows: list[dict]) -> Metering:
    pools: dict[str, _Pool] = {}
    for row in rows:
        timing = row.get("timing_by_agent_type")
        for agent_type, entry in row["by_agent_type"].items():
            cost = _number(entry, "cost_usd")
            count = _dispatch_count(entry)
            if cost is None or count is None:
                continue
            pool = pools.setdefault(agent_type, _Pool())
            pool.usd += cost
            pool.dispatches += count
            pool.sessions += 1
            wall = (
                _number(timing.get(agent_type), "wall_s")
                if isinstance(timing, dict)
                else None
            )
            if wall is not None:
                pool.wall_s += wall
                pool.timed_dispatches += count
    return Metering(
        {
            agent_type: AgentMeter(
                per_dispatch_usd=pool.usd / pool.dispatches,
                per_dispatch_wall_s=(
                    pool.wall_s / pool.timed_dispatches
                    if pool.timed_dispatches
                    else None
                ),
                dispatches=pool.dispatches,
                sessions=pool.sessions,
            )
            for agent_type, pool in pools.items()
        }
    )


def _number(entry: object, key: str) -> float | None:
    value = entry.get(key) if isinstance(entry, dict) else None
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    return float(value) if ok else None


def _dispatch_count(entry: object) -> int | None:
    count = entry.get(DISPATCHES_KEY) if isinstance(entry, dict) else None
    ok = isinstance(count, int) and not isinstance(count, bool) and count > 0
    return count if ok else None
