"""Write a `cost-metering.jsonl` the way the meter does: one cumulative snapshot row per session."""

from __future__ import annotations

import json
from pathlib import Path


def meter_row(
    transcript: str, costs: dict[str, float], walls: dict[str, float] | None = None
) -> dict:
    row = {
        "transcript": transcript,
        "by_agent_type": {agent: {"cost_usd": usd} for agent, usd in costs.items()},
    }
    if walls is not None:
        row["timing_by_agent_type"] = {
            agent: {"wall_s": seconds, "tool_s": 0.0}
            for agent, seconds in walls.items()
        }
    return row


def write_metering(path: Path, rows: list[dict | str]) -> Path:
    lines = [row if isinstance(row, str) else json.dumps(row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_agent_costs(path: Path, costs: dict[str, float]) -> Path:
    """One session whose agents (plugin names, as in `correctness-review`) each cost what `costs` says."""
    row = meter_row(
        "one-session", {f"dev-team:{agent}": usd for agent, usd in costs.items()}
    )
    return write_metering(path, [row])
