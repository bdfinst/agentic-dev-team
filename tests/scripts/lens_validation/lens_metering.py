"""Write a `cost-metering.jsonl` the way the meter does: one cumulative snapshot row per session."""

from __future__ import annotations

import json
from pathlib import Path

from lens_world import LENS, LensWorld

# Dispatches a session counts for each agent `write_dispatch_costs` writes.
DISPATCHES_PER_SESSION = 4


def meter_row(
    transcript: str,
    costs: dict[str, float],
    walls: dict[str, float] | None = None,
    dispatches: dict[str, int] | None = None,
) -> dict:
    """A session row: `costs` are whole-session dollars; `dispatches` counts the dispatches behind them."""
    row = {
        "transcript": transcript,
        "by_agent_type": {
            agent: {
                "cost_usd": usd,
                **(
                    {"dispatches": dispatches[agent]}
                    if dispatches and agent in dispatches
                    else {}
                ),
            }
            for agent, usd in costs.items()
        },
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


def write_dispatch_costs(path: Path, per_dispatch_usd: dict[str, float]) -> Path:
    """One session in which each agent (plugin names, as in `correctness-review`) ran
    `DISPATCHES_PER_SESSION` dispatches at the per-dispatch cost given."""
    qualified = {f"dev-team:{agent}": usd for agent, usd in per_dispatch_usd.items()}
    row = meter_row(
        "one-session",
        {agent: usd * DISPATCHES_PER_SESSION for agent, usd in qualified.items()},
        dispatches=dict.fromkeys(qualified, DISPATCHES_PER_SESSION),
    )
    return write_metering(path, [row])


def metered_world(world: LensWorld, per_dispatch_usd: float = 1.0) -> LensWorld:
    """`world` whose metering counts the dispatches of every agent a run uses, at `per_dispatch_usd` each."""
    write_dispatch_costs(
        world.metering_path,
        {"correctness-review": per_dispatch_usd, LENS: per_dispatch_usd},
    )
    return world
