#!/usr/bin/env python3
"""Merge partition reviewers' JSON results into one vet report (#2664).

Each argument is ``<partition>=<path>``, where the file holds one reviewer's
raw output. Prose around the JSON object is tolerated: the first ``{`` to the
last ``}`` is parsed. A file that holds no parsable object counts as a failed
reviewer, so an unexamined partition can never pass.

Prints ``{"status", "reviewers": [{"partition", "status", "summary"}],
"issues": [...each tagged with "partition"], "summary"}`` and exits 0, or
exits 2 on a malformed argument.

Stdlib only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

#: Worst first: the report takes the worst reviewer status.
STATUS_ORDER = ("fail", "warn", "pass", "skip")


def parse_result(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("status") not in STATUS_ORDER:
        return None
    return data


def merge(results: dict[str, str]) -> dict:
    reviewers, issues = [], []
    for partition, text in results.items():
        data = parse_result(text)
        if data is None:
            data = {
                "status": "fail",
                "issues": [
                    {
                        "lens": "vet",
                        "severity": "error",
                        "confidence": "none",
                        "file": "",
                        "line": 0,
                        "message": (
                            f"The {partition} reviewer returned no parsable result, "
                            "so its part of the change was not examined."
                        ),
                    }
                ],
                "summary": "No parsable result.",
            }
        reviewers.append(
            {
                "partition": partition,
                "status": data["status"],
                "summary": data.get("summary", ""),
            }
        )
        issues += [{**i, "partition": partition} for i in data.get("issues", [])]
    statuses = [r["status"] for r in reviewers] or ["skip"]
    status = min(statuses, key=STATUS_ORDER.index)
    counts = {
        s: sum(i.get("severity") == s for i in issues)
        for s in ("error", "warning", "suggestion")
    }
    summary = (
        f"{status}: {counts['error']} error(s), {counts['warning']} warning(s), "
        f"{counts['suggestion']} suggestion(s) from {len(reviewers)} reviewer(s)."
    )
    return {
        "status": status,
        "reviewers": reviewers,
        "issues": issues,
        "summary": summary,
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    results = {}
    for arg in args:
        partition, sep, path = arg.partition("=")
        if not sep or not partition or not path:
            print(
                f"merge_results: expected <partition>=<path>, got {arg!r}",
                file=sys.stderr,
            )
            return 2
        try:
            results[partition] = Path(path).read_text(encoding="utf-8")
        except OSError:
            results[partition] = ""
    print(json.dumps(merge(results), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
