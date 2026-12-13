"""plugins/dev-team/scripts/tier_report.py — report build-side tier escalation.

Reads the tier log (`.claude/metrics/model-tiers.jsonl`) and the cost log
(`.claude/metrics/cost-metering.jsonl`) and prints, per signal that fired:

- fire rate: decide rows where the signal fired / decide rows. Rows written
  with escalation off (shadow rows) are counted and reported apart from live
  rows, so a signal's live rate is not diluted by dispatches that never moved.
- tiers: each `start_tier -> dispatch_tier` pair seen on live rows where it fired.
- escalated-attempt pass rate: of the dispatches the signal raised, the share
  whose next attempt (the next outcome row of the same run and task type)
  passed. `n/a` when no raised dispatch has a next attempt.
- added cost (est.): per raised dispatch, the agent's mean per-dispatch
  usage priced at the dispatch tier minus the same usage at the start tier.
  The mean is the agent's usage in the cost log divided by its decide rows.
  `n/a` when any raised dispatch lacks usage or a price.

Only build rows count: task types ending in `:build` or `:test-writing`.
`/code-review` writes decide and outcome rows to the same log under
`<agent>:code-review`; the census counts those as `other-skill rows skipped`
and they feed no signal.

A dispatch raised by several signals counts toward each of them. A signal row
marked `ignored` (an agent that cannot escalate) counts as fired, but its
dispatch stays at the start tier, so it adds no escalated attempt or cost. An
empty log prints a census of zero counts and no rates. Lines that match no known
row shape are skipped and counted, as are cost-log lines that are not usable.

Cost data is read through `hooks/lib/pricing.py`, not `cost_meter.py`'s
reader: that reader is private, raises on non-UTF-8 bytes, and keeps rows of
any shape, while this report must skip and count unusable lines.

Usage: tier_report.py [--root DIR] [--cost-log FILE] [--pricing FILE] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
_PLUGIN_DIR = _SCRIPTS_DIR.parent
for _dir in (_SCRIPTS_DIR / "lib", _PLUGIN_DIR / "hooks" / "lib"):
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import tier_attempts
import tier_log
from pricing import cost, load_pricing, rate
from tier_signals import contract

COST_LOG_RELPATH = Path(".claude") / "metrics" / "cost-metering.jsonl"
DEFAULT_PRICING = _PLUGIN_DIR / "knowledge" / "model-pricing.json"
NOT_AVAILABLE = "n/a"
TIER_ARROW = "->"
# The kinds of task type the build side writes (`<agent>:build`,
# `<agent>:test-writing`); `/code-review` writes `<agent>:code-review`.
BUILD_TASK_KINDS = (contract.DISPATCH_BUILD, contract.TEST_WRITING_TASK_TYPE)
USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)


def _is_other_skill_row(row: dict) -> bool:
    """A decision or outcome row of a task type the build side does not write."""
    task_type = row.get("task_type")
    return (
        tier_log.row_kind(row) in (tier_log.KIND_DECISION, tier_log.KIND_OUTCOME)
        and isinstance(task_type, str)
        and contract.task_kind(task_type) not in BUILD_TASK_KINDS
    )


def _is_usable_decision(row: dict) -> bool:
    signals = row["signals"]
    return (
        isinstance(signals, list)
        and all(isinstance(s, dict) and isinstance(s.get("id"), str) for s in signals)
        and all(isinstance(row[k], str) for k in ("run_id", "task_type", "agent"))
        and all(
            isinstance(row[k], str) for k in ("start_tier", "dispatch_tier", "mode")
        )
    )


def _is_usable_outcome(row: dict) -> bool:
    return all(isinstance(row[k], str) for k in ("run_id", "task_type", "result"))


def pair_follow_ups(rows: list[dict]) -> list[tuple[dict, dict | None]]:
    """Each decision row with the outcome row that follows it, in append order.

    The follow-up is the next outcome row of the same run and task type, taken
    before another decision of that run and task type; None when there is none.
    """
    pending: dict[tuple[str, str], int] = {}
    pairs: list[list] = []
    for row in rows:
        kind = tier_log.row_kind(row)
        if kind == tier_log.KIND_DECISION and _is_usable_decision(row):
            pending[(row["run_id"], row["task_type"])] = len(pairs)
            pairs.append([row, None])
        elif kind == tier_log.KIND_OUTCOME and _is_usable_outcome(row):
            index = pending.pop((row["run_id"], row["task_type"]), None)
            if index is not None:
                pairs[index][1] = row
    return [(decision, outcome) for decision, outcome in pairs]


def _latest_usage_by_transcript(cost_rows: list[dict]) -> list[dict]:
    """The `by_agent_type` usage of the last row of each transcript."""
    latest: dict[object, dict] = {}
    for index, row in enumerate(cost_rows):
        by_agent = row.get("by_agent_type") if isinstance(row, dict) else None
        if isinstance(by_agent, dict):
            latest[row.get("transcript", index)] = by_agent
    return list(latest.values())


def _add_usage(totals: Counter, usage: dict) -> bool:
    """Add `usage`'s numeric token fields to `totals`; whether any was found."""
    found = False
    for field in USAGE_FIELDS:
        value = usage.get(field)
        if isinstance(value, (int, float)):
            totals[field] += value
            found = True
    return found


def _agent_usage_totals(usage_by_transcript: list[dict], agent: str) -> Counter | None:
    """Summed usage of `agent` across transcripts, or None when none is recorded."""
    totals: Counter = Counter()
    found = False
    for by_agent in usage_by_transcript:
        for name, usage in by_agent.items():
            if isinstance(usage, dict) and name.rpartition(":")[2] == agent:
                found = _add_usage(totals, usage) or found
    return totals if found else None


def _mean_usage_by_agent(
    cost_rows: list[dict], dispatches_by_agent: Counter
) -> dict[str, dict]:
    """Per agent, its mean per-dispatch usage: the usage the cost log holds for
    the agent (last row of each transcript) over the agent's decide rows."""
    usage_by_transcript = _latest_usage_by_transcript(cost_rows)
    means: dict[str, dict] = {}
    for agent, dispatches in dispatches_by_agent.items():
        totals = _agent_usage_totals(usage_by_transcript, agent)
        if totals is not None:
            means[agent] = {f: totals[f] / dispatches for f in USAGE_FIELDS}
    return means


def _added_cost(decision: dict, means: dict[str, dict], pricing: dict) -> float | None:
    usage = means.get(decision["agent"])
    start_rate = rate(pricing, decision["start_tier"])
    dispatch_rate = rate(pricing, decision["dispatch_tier"])
    if usage is None or start_rate is None or dispatch_rate is None:
        return None
    return cost(usage, dispatch_rate, pricing) - cost(usage, start_rate, pricing)


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def build_report(
    rows: list[dict],
    cost_rows: list[dict],
    pricing: dict,
    *,
    cost_rows_skipped: int,
    log_line_count: int,
) -> dict:
    """The report as plain data. `rows` is every tier-log row in append order;
    `log_line_count` is the log's non-blank line count, so the census can name
    the lines no row accounts for; `cost_rows_skipped` is the cost-log line count
    `read_cost_rows` skipped."""
    other_skill = sum(1 for r in rows if _is_other_skill_row(r))
    rows = [r for r in rows if not _is_other_skill_row(r)]
    pairs = pair_follow_ups(rows)
    decisions = [decision for decision, _ in pairs]
    live = [d for d in decisions if d["mode"] == contract.MODE_ON]
    means = _mean_usage_by_agent(cost_rows, Counter(d["agent"] for d in decisions))

    signals: dict[str, dict] = {}

    def entry(signal_id: str) -> dict:
        return signals.setdefault(
            signal_id,
            {
                "signal": signal_id,
                "fired": 0,
                "shadow_fired": 0,
                "tiers": Counter(),
                "escalated": 0,
                "attempts": 0,
                "passes": 0,
                "costs": [],
            },
        )

    for decision, outcome in pairs:
        is_live = decision["mode"] == contract.MODE_ON
        for signal_id in {s["id"] for s in decision["signals"]}:
            item = entry(signal_id)
            if not is_live:
                item["shadow_fired"] += 1
                continue
            item["fired"] += 1
            pair = f"{decision['start_tier']}{TIER_ARROW}{decision['dispatch_tier']}"
            item["tiers"][pair] += 1
            if decision["dispatch_tier"] == decision["start_tier"]:
                continue
            item["escalated"] += 1
            item["costs"].append(_added_cost(decision, means, pricing))
            if outcome is not None:
                item["attempts"] += 1
                item["passes"] += outcome["result"] == tier_attempts.RESULT_PASS

    shadow_total = len(decisions) - len(live)
    report_signals = []
    for item in sorted(signals.values(), key=lambda i: i["signal"]):
        costs = item.pop("costs")
        item["tiers"] = dict(sorted(item["tiers"].items()))
        item["fire_rate"] = _ratio(item["fired"], len(live))
        item["shadow_fire_rate"] = _ratio(item["shadow_fired"], shadow_total)
        item["pass_rate"] = _ratio(item["passes"], item["attempts"])
        item["added_cost_usd"] = sum(costs) if costs and None not in costs else None
        report_signals.append(item)

    outcomes = sum(
        1
        for r in rows
        if tier_log.row_kind(r) == tier_log.KIND_OUTCOME and _is_usable_outcome(r)
    )
    recorders = sum(1 for r in rows if tier_log.row_kind(r) == tier_log.KIND_RECORDER)
    return {
        "census": {
            "decisions": len(decisions),
            "live": len(live),
            "shadow": shadow_total,
            "outcomes": outcomes,
            "recorders": recorders,
            "other_skill": other_skill,
            "cost_rows_skipped": cost_rows_skipped,
            "skipped": log_line_count
            - (len(decisions) + outcomes + recorders + other_skill),
        },
        "signals": report_signals,
    }


def _format_or_na(value: float | None, template: str) -> str:
    return NOT_AVAILABLE if value is None else template.format(value)


def render_text(report: dict) -> str:
    census = report["census"]
    lines = [
        "Tier report",
        f"decisions: {census['decisions']} (live {census['live']}, shadow {census['shadow']})",
        f"outcomes: {census['outcomes']}",
        f"recorder rows: {census['recorders']}",
        f"other-skill rows skipped: {census['other_skill']}",
        f"skipped lines: {census['skipped']}",
        f"skipped cost-log lines: {census['cost_rows_skipped']}",
    ]
    for item in report["signals"]:
        tiers = ", ".join(f"{pair} x{n}" for pair, n in item["tiers"].items())
        fire = _format_or_na(item["fire_rate"], "{:.0%}")
        shadow = _format_or_na(item["shadow_fire_rate"], "{:.0%}")
        passed = _format_or_na(item["pass_rate"], "{:.0%}")
        live_part = f"({item['fired']}/{census['live']} live)"
        shadow_part = f"({item['shadow_fired']}/{census['shadow']})"
        lines += [
            "",
            f"signal: {item['signal']}",
            f"  fire rate: {fire} {live_part}; shadow {shadow} {shadow_part}",
            f"  tiers: {tiers or NOT_AVAILABLE}",
            f"  escalated-attempt pass rate: {passed} ({item['passes']}/{item['attempts']})",
            f"  added cost (est.): {_format_or_na(item['added_cost_usd'], '${:.4f}')}",
        ]
    return "\n".join(lines) + "\n"


def read_cost_rows(path: Path) -> tuple[list[dict], int]:
    """The usable cost-log rows and the count of lines skipped.

    A line is skipped when it is not UTF-8, not JSON, not an object, or its
    `transcript` is not a string (it keys the per-session grouping)."""
    try:
        data = path.read_bytes()
    except OSError:
        return [], 0
    rows: list[dict] = []
    skipped = 0
    for raw in data.splitlines():
        if not raw.strip():
            continue
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            skipped += 1
            continue
        if isinstance(row, dict) and isinstance(row.get("transcript", ""), str):
            rows.append(row)
        else:
            skipped += 1
    return rows, skipped


def count_log_lines(root: Path) -> int:
    """Non-blank lines in the tier log; a missing or unreadable log has none."""
    try:
        text = tier_log.tier_log_path(root).read_text(encoding="utf-8")
    except OSError:
        return 0
    return sum(1 for line in text.splitlines() if line.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tier_report.py", description=__doc__)
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--cost-log", type=Path, default=None)
    parser.add_argument("--pricing", type=Path, default=DEFAULT_PRICING)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    root = tier_log.resolve_root(args.root)
    cost_rows, cost_rows_skipped = read_cost_rows(
        args.cost_log or root / COST_LOG_RELPATH
    )
    report = build_report(
        tier_log.read_rows(root),
        cost_rows,
        load_pricing(args.pricing),
        cost_rows_skipped=cost_rows_skipped,
        log_line_count=count_log_lines(root),
    )
    print(json.dumps(report, indent=2) if args.as_json else render_text(report), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
