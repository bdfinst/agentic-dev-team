#!/usr/bin/env python3
"""Record one review engine's run on a branch diff, for paired comparison.

`/vet` records its own merged result (``merge_results.py`` output) and, with
``--paired``, the ``/dev-team:code-review --json`` result for the same diff.
Each run appends one row to ``.claude/metrics/review-engine-runs.jsonl``::

    {"ts", "engine": "vet"|"code-review", "role": "gate"|"shadow",
     "head", "base", "status", "agents": [...],
     "findings": [{"file_key", "line", "severity", "lens"}]}

``head`` and ``base`` (the merge base) pair two engines' runs on the same
diff. A finding's file is kept only as ``file_key``, a truncated sha256 of its
path: the row holds no path, code, or message text. ``compare_engines.py``
reads the stream.

Exit 0: row written. Exit 2: bad input or git failure, nothing written.

Stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ENGINES = ("vet", "code-review")
ROLES = ("gate", "shadow")
STREAM = Path(".claude") / "metrics" / "review-engine-runs.jsonl"
SEVERITIES = ("error", "warning", "suggestion")


def file_key(path: str) -> str:
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:16]


def _finding(issue: dict, lens: str) -> dict:
    severity = issue.get("severity")
    line = issue.get("line")
    return {
        "file_key": file_key(str(issue.get("file") or "")),
        "line": line if isinstance(line, int) else 0,
        "severity": severity if severity in SEVERITIES else "unknown",
        "lens": str(issue.get("lens") or lens),
    }


def _partition(label: str) -> str:
    """The partition of a reviewer label: `changed-code-2` (a card group,
    `/vet --group-budget`) is the changed-code partition's vetter."""
    head, _, tail = label.rpartition("-")
    return head if head and tail.isdigit() else label


def vet_run(result: dict) -> tuple[str, list[str], list[dict]]:
    """Status, dispatched agents, and findings from `merge_results.py`
    output."""
    agents = sorted(
        {
            f"vet:{_partition(str(r.get('partition', '')))}-vetter"
            for r in result.get("reviewers", [])
            if r.get("status") != "skip"
        }
    )
    findings = [_finding(i, "vet") for i in result.get("issues", [])]
    return str(result.get("status", "")), agents, findings


def code_review_run(result: dict) -> tuple[str, list[str], list[dict]]:
    """Status, dispatched agents, and findings from `/dev-team:code-review
    --json` output."""
    agents, findings = [], []
    for agent in result.get("agents", []):
        name = str(agent.get("agentName", ""))
        if agent.get("status") != "skip":
            agents.append(name)
        findings += [_finding(i, name) for i in agent.get("issues", [])]
    return str(result.get("overall", "")), sorted(agents), findings


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()


def build_row(engine: str, role: str, result: dict, head: str, base: str) -> dict:
    status, agents, findings = (vet_run if engine == "vet" else code_review_run)(result)
    return {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "engine": engine,
        "role": role,
        "head": head,
        "base": base,
        "status": status,
        "agents": agents,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--engine", choices=ENGINES, required=True)
    parser.add_argument("--role", choices=ROLES, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--base", required=True, help="base ref of the diff")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        text = args.result.read_text(encoding="utf-8")
        start, end = text.find("{"), text.rfind("}")
        result = json.loads(text[start : end + 1])
        if not isinstance(result, dict):
            raise TypeError("result is not a JSON object")
        head = _git(args.root, "rev-parse", "HEAD")
        base = _git(args.root, "merge-base", args.base, "HEAD")
    except (OSError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"record_run: {exc}", file=sys.stderr)
        return 2
    row = build_row(args.engine, args.role, result, head, base)
    stream = args.root / STREAM
    stream.parent.mkdir(parents=True, exist_ok=True)
    with stream.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    print(
        f"record_run: {args.engine} {args.role} run recorded ({len(row['findings'])} finding(s))"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
