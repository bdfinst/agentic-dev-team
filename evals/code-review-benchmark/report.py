"""Report generator for the /code-review benchmark harness (#821).

Reads `results.jsonl` (+ `skipped.jsonl`) and writes `report.md`, in order:

- A summary: overall recall, the skipped count, and the total cost (summed
  across both files).
- Findings per case on each side, and the fixed-revision false-positive rate
  (or a note that no fixed review ran).
- Recall by dataset and by project.
- Missed Defects, the issue's explicit "actionable part I actually want to
  read".
- Test verification, only when a record has a verification result.
- A noise summary, so the operator can eyeball whether the flow is
  quiet-and-precise or noisy-and-broad.
- Skipped, only when `skipped.jsonl` has rows.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except (json.JSONDecodeError, ValueError):
                continue
    return records


# Metric helpers, grouped by denominator.
#
# Attempted runs: every record in results.jsonl.
def _recall(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    records = list(records)
    attempted = len(records)
    hits = sum(1 for r in records if r.get("hit"))
    return {
        "attempted": attempted,
        "hits": hits,
        "recall": (hits / attempted) if attempted else None,
    }


def _fmt_recall(stats: dict[str, Any]) -> str:
    if stats["recall"] is None:
        return "n/a (0 attempted)"
    return f"{stats['hits']}/{stats['attempted']} ({stats['recall']:.0%})"


# Runs with a scored review of one side: findings per case.
def _findings_per_case(finding_counts: Iterable[int]) -> dict[str, Any]:
    """Findings on one side over the runs whose review of that side was scored."""
    counts = list(finding_counts)
    cases = len(counts)
    findings = sum(counts)
    return {
        "cases": cases,
        "findings": findings,
        "mean": (findings / cases) if cases else None,
    }


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _fmt_findings_per_case(
    label: str, stats: dict[str, Any], denominator_label: str
) -> str:
    if stats["mean"] is None:
        return f"{label}: n/a (0 {denominator_label})"
    return (
        f"{label}: {stats['mean']:.1f} "
        f"({_plural(stats['findings'], 'finding')} over "
        f"{_plural(stats['cases'], 'case')})"
    )


NO_REASON_RECORDED = "no reason recorded"


# Completed fixed reviews: the fixed-revision rate. Skipped and absent fixed
# reviews are counted but never enter a denominator.
def _fixed_review_tally(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Split records by the state of their fixed review.

    Only `completed_reviews` is a denominator. A skipped review has no scored
    result and a record with no `fixed_review` key (`--no-fixed-review`, a
    legacy record) never had one, so both are counted but kept out of every
    rate. `skip_reasons` tallies the skipped reviews by their recorded reason.
    """
    completed: list[dict[str, Any]] = []
    skip_reasons: Counter[str] = Counter()
    skipped_count = 0
    absent_count = 0
    for r in records:
        fixed = r.get("fixed_review")
        if fixed is None:
            absent_count += 1
        elif fixed.get("skipped"):
            skipped_count += 1
            skip_reasons[fixed.get("reason") or NO_REASON_RECORDED] += 1
        else:
            completed.append(fixed)
    return {
        "completed_reviews": completed,
        "skipped_count": skipped_count,
        "skip_reasons": skip_reasons,
        "absent_count": absent_count,
        "false_positive_count": sum(1 for f in completed if f.get("false_positive")),
    }


def _fmt_fixed_false_positive_rate(tally: dict[str, Any]) -> str:
    completed = len(tally["completed_reviews"])
    if not completed:
        return "n/a (0 completed)"
    false_positives = tally["false_positive_count"]
    return f"{false_positives}/{completed} ({false_positives / completed:.0%})"


def _findings_section(results: list[dict[str, Any]]) -> list[str]:
    """Findings per case per side, plus the fixed-revision false-positive rate.

    The fixed-revision metrics are omitted when no record has a fixed review.
    """
    tally = _fixed_review_tally(results)
    lines = ["## Findings and fixed-revision false positives", ""]
    lines.append(
        _fmt_findings_per_case(
            "Buggy-revision findings per case",
            _findings_per_case(len(r.get("findings") or []) for r in results),
            "cases",
        )
    )
    if not tally["completed_reviews"] and not tally["skipped_count"]:
        lines.append("No fixed review was run.")
        lines.append("")
        return lines

    fixed_stats = _findings_per_case(
        len(f.get("findings") or []) for f in tally["completed_reviews"]
    )
    lines.append(
        _fmt_findings_per_case(
            "Fixed-revision findings per case", fixed_stats, "completed"
        )
    )
    lines.append(
        "Fixed-revision false-positive rate (fix-hunk proxy): "
        f"{_fmt_fixed_false_positive_rate(tally)}"
    )
    lines.append(f"Fixed review skipped: {tally['skipped_count']}")
    lines.extend(
        f"  - {reason}: {count}"
        for reason, count in tally["skip_reasons"].most_common()
    )
    lines.append(f"No fixed review recorded: {tally['absent_count']}")
    lines.append("")
    return lines


def _fmt_hunk_location(hunk: dict[str, Any]) -> str:
    """`file:start-end`, or `file:before/after (insertion)` for an addition-only
    hunk, whose old range is empty (`end_line < start_line`)."""
    file, start, end = hunk.get("file"), hunk.get("start_line"), hunk.get("end_line")
    if isinstance(start, int) and isinstance(end, int) and end < start:
        return f"{file}:{start}/{start + 1} (insertion)"
    return f"{file}:{start}-{end}"


def _group_by(
    records: list[dict[str, Any]], key: Callable[[dict[str, Any]], Any]
) -> dict[Any, list[dict[str, Any]]]:
    grouped: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        grouped[key(r)].append(r)
    return grouped


def build_report(results_dir: Any) -> str:
    """Build the report.md text from `results_dir`'s results.jsonl/skipped.jsonl."""
    results_dir = Path(results_dir)
    results = _read_jsonl(results_dir / "results.jsonl")
    skipped = _read_jsonl(results_dir / "skipped.jsonl")

    lines: list[str] = ["# /code-review Benchmark Report", ""]

    overall = _recall(results)
    lines.append(f"Overall recall: {_fmt_recall(overall)}")
    if skipped:
        lines.append(f"Skipped: {len(skipped)} (see Skipped section below)")
    # #1000: sum cost_usd across BOTH results.jsonl and skipped.jsonl — a
    # case skipped for "unparseable --json output" still paid for a real
    # dispatch, so its cost counts too. `.get("cost_usd") or 0.0` treats a
    # missing/None field (a case that never dispatched, or an older record
    # from before this field existed) as $0.00 rather than raising.
    total_cost = sum((r.get("cost_usd") or 0.0) for r in list(results) + list(skipped))
    lines.append(f"Total cost: ${total_cost:.2f}")
    lines.append("")

    lines.extend(_findings_section(results))

    lines.append("## Recall by dataset")
    lines.append("")
    lines.append("| Dataset | Hits | Attempted | Recall |")
    lines.append("| --- | --- | --- | --- |")
    by_dataset = _group_by(results, lambda r: r.get("dataset", "unknown"))
    for dataset, recs in sorted(by_dataset.items()):
        stats = _recall(recs)
        lines.append(
            f"| {dataset} | {stats['hits']} | {stats['attempted']} | "
            f"{stats['recall']:.0%} |"
            if stats["recall"] is not None
            else f"| {dataset} | 0 | 0 | n/a |"
        )
    lines.append("")

    lines.append("## Recall by project")
    lines.append("")
    lines.append("| Dataset | Project | Hits | Attempted | Recall |")
    lines.append("| --- | --- | --- | --- | --- |")
    by_project = _group_by(results, lambda r: (r.get("dataset"), r.get("project")))
    for (dataset, project), recs in sorted(by_project.items()):
        stats = _recall(recs)
        recall_str = f"{stats['recall']:.0%}" if stats["recall"] is not None else "n/a"
        lines.append(
            f"| {dataset} | {project} | {stats['hits']} | {stats['attempted']} | {recall_str} |"
        )
    lines.append("")

    lines.append("## Missed Defects")
    lines.append("")
    misses = [r for r in results if not r.get("hit")]
    if not misses:
        lines.append("None — every attempted bug was hit.")
    else:
        for r in misses:
            hunks = r.get("ground_truth_hunks") or []
            location = "; ".join(_fmt_hunk_location(h) for h in hunks)
            lines.append(
                f"### {r.get('dataset')} / {r.get('project')} / bug {r.get('bug_id')}"
            )
            lines.append("")
            lines.append(f"- Ground truth: {location or 'unknown'}")
            if r.get("description"):
                lines.append(f"- Description: {r.get('description')}")
            lines.append(f"- Raw output: {r.get('raw_output_path')}")
            lines.append("")
    lines.append("")

    verified = [r for r in results if r.get("test_verification") is not None]
    if verified:
        reproduced = sum(
            1 for r in verified if r["test_verification"].get("reproduced")
        )
        lines.append("## Test verification")
        lines.append("")
        lines.append(
            f"Buggy revision reproduced a failing test: {reproduced}/{len(verified)}"
        )
        lines.append("")

    lines.append("## Noise summary")
    lines.append("")
    hit_records = [r for r in results if r.get("hit")]
    if hit_records:
        avg_unmatched = sum(
            len(r.get("unmatched_findings") or []) for r in hit_records
        ) / len(hit_records)
        lines.append(f"Average unmatched findings per hit run: {avg_unmatched:.1f}")
    else:
        lines.append("No hit runs to compute noise from.")
    lines.append("")

    if skipped:
        lines.append("## Skipped")
        lines.append("")
        for s in skipped:
            lines.append(
                f"- {s.get('dataset')} / {s.get('project')} / bug {s.get('bug_id')}: "
                f"{s.get('reason')}"
            )
        lines.append("")

    return "\n".join(lines)


def write_report(results_dir: Any) -> Path:
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    report_text = build_report(results_dir)
    report_path = results_dir / "report.md"
    report_path.write_text(report_text, encoding="utf-8")
    return report_path


if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "evals/code-review-benchmark/results"
    path = write_report(target)
    print(f"Wrote {path}")
