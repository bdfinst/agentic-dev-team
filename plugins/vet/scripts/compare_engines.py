#!/usr/bin/env python3
"""Compare vet with `/dev-team:code-review` on real work.

Reads ``.claude/metrics/review-engine-runs.jsonl`` (``record_run.py``) and
pairs each diff's latest vet run with its latest code-review run, by ``head``
and ``base``. For the paired diffs it reports, per engine, the findings by
severity, the findings only that engine raised, and the overlap: two findings
match when they have the same file and lines at most
``LINE_TOLERANCE`` apart, each finding matching at most once.

With ``--cost`` (``.claude/metrics/cost-metering.jsonl``) it adds each engine's
reviewer cost per run: the reviewer agent types' cost from each transcript's
latest row, summed and divided by that engine's run count. The orchestrating
main loop is in neither figure. Cost-metering rows have no diff key, so this
cost covers every recorded run, paired or not.

Prints JSON, or Markdown with ``--format markdown``. Exit 0, or 2 on
unreadable input.

Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LINE_TOLERANCE = 3
SEVERITIES = ("error", "warning", "suggestion", "unknown")
VETTERS = frozenset({"changed-code-vetter", "system-vetter"})


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def pair_runs(runs: list[dict]) -> list[tuple[dict, dict]]:
    """The latest vet and code-review run of each diff both engines ran on,
    oldest diff first."""
    latest: dict[tuple, dict[str, dict]] = {}
    for run in sorted(runs, key=lambda r: str(r.get("ts", ""))):
        key = (run.get("head"), run.get("base"))
        latest.setdefault(key, {})[run.get("engine")] = run
    return [
        (by_engine["vet"], by_engine["code-review"])
        for by_engine in latest.values()
        if "vet" in by_engine and "code-review" in by_engine
    ]


def match_findings(left: list[dict], right: list[dict]) -> int:
    """How many findings in `left` match a distinct finding in `right`."""
    unused = list(right)
    matched = 0
    for finding in left:
        for i, other in enumerate(unused):
            if (
                finding.get("file_key") == other.get("file_key")
                and abs(int(finding.get("line", 0)) - int(other.get("line", 0)))
                <= LINE_TOLERANCE
            ):
                del unused[i]
                matched += 1
                break
    return matched


def _severities(findings: list[dict]) -> dict[str, int]:
    counts = dict.fromkeys(SEVERITIES, 0)
    for f in findings:
        counts[f.get("severity") if f.get("severity") in counts else "unknown"] += 1
    return counts


def _bare(agent_type: str) -> str:
    return agent_type.rsplit(":", 1)[-1]


def reviewer_cost(cost_rows: list[dict]) -> dict[str, float]:
    """Reviewer cost by engine, from each transcript's latest row."""
    latest: dict[str, dict] = {}
    for row in sorted(cost_rows, key=lambda r: str(r.get("timestamp", ""))):
        latest[str(row.get("transcript", ""))] = row
    cost = {"vet": 0.0, "code-review": 0.0}
    for row in latest.values():
        for agent_type, slim in (row.get("by_agent_type") or {}).items():
            name = _bare(agent_type)
            usd = float((slim or {}).get("cost_usd") or 0)
            if name in VETTERS:
                cost["vet"] += usd
            elif name.endswith("-review"):
                cost["code-review"] += usd
    return cost


def compare(runs: list[dict], cost_rows: list[dict] | None = None) -> dict:
    pairs = pair_runs(runs)
    report: dict = {"pairs": len(pairs), "engines": {}}
    totals = {"vet": [], "code-review": []}
    for vet, code_review in pairs:
        totals["vet"].append(vet.get("findings") or [])
        totals["code-review"].append(code_review.get("findings") or [])
    overlap = sum(
        match_findings(v, c)
        for v, c in zip(totals["vet"], totals["code-review"], strict=True)
    )
    for engine, per_pair in totals.items():
        findings = [f for pair in per_pair for f in pair]
        report["engines"][engine] = {
            "findings": len(findings),
            "bySeverity": _severities(findings),
            "unique": len(findings) - overlap,
        }
    report["overlap"] = overlap
    if cost_rows is not None:
        cost = reviewer_cost(cost_rows)
        for engine, entry in report["engines"].items():
            count = sum(r.get("engine") == engine for r in runs)
            entry["runs"] = count
            entry["reviewerCostPerRun"] = (
                round(cost[engine] / count, 4) if count else None
            )
    return report


def to_markdown(report: dict) -> str:
    lines = [
        f"Paired diffs: {report['pairs']}. Overlapping findings: {report['overlap']}.",
        "",
    ]
    for engine, e in report["engines"].items():
        sev = ", ".join(f"{k} {v}" for k, v in e["bySeverity"].items() if v)
        line = f"- {engine}: {e['findings']} finding(s) ({sev or 'none'}), {e['unique']} only from {engine}"
        if "reviewerCostPerRun" in e:
            line += f"; reviewer cost per run ${e['reviewerCostPerRun']} over {e['runs']} run(s)"
        lines.append(line + ".")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--runs", type=Path, default=Path(".claude/metrics/review-engine-runs.jsonl")
    )
    parser.add_argument("--cost", type=Path, help="cost-metering.jsonl")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args(argv)
    try:
        runs = read_jsonl(args.runs)
        cost_rows = read_jsonl(args.cost) if args.cost else None
    except OSError as exc:
        print(f"compare_engines: {exc}", file=sys.stderr)
        return 2
    report = compare(runs, cost_rows)
    if args.format == "markdown":
        sys.stdout.write(to_markdown(report))
    else:
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
