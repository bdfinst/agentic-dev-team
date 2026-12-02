#!/usr/bin/env python3
"""Deterministic /ship resume-guard verdict (#2213).

Replaces the model-applied verdict tree in ``skills/ship`` Step 1a. ``verdict``
is pure; ``probe`` is the I/O boundary (``gh`` via argv lists, never a shell
string). Verdicts: ``shipped | monitor | resume | first-run | probe-failed``. ``probe-failed`` is fail-safe —
the caller must ask the human, never assume ``first-run``.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

CLOSE_KEYWORDS = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"


def _closes(pr: dict, n: int) -> bool:
    body = pr.get("body") or ""
    return bool(re.search(rf"(?i)\b{CLOSE_KEYWORDS}\s+#{n}\b", body)) or \
        pr.get("headRefName") == f"issue-{n}"


def verdict(issue: int, issue_state: dict, prs: list[dict],
            artifacts: bool) -> dict:
    """``issue_state``: {n: "OPEN"|"CLOSED"}; ``prs``: gh pr rows (all states)."""
    if issue_state.get(issue) == "CLOSED":
        return {"verdict": "shipped", "signal": "issue-closed"}

    merged = [p for p in prs if p.get("state") == "MERGED" and _closes(p, issue)]
    if merged:
        return {"verdict": "shipped", "signal": "merged-pr", "pr": merged[0]["number"]}

    blockers = [p for p in prs if p.get("state") == "OPEN" and _closes(p, issue)]
    if blockers:
        return {"verdict": "monitor", "signal": "open-pr", "pr": blockers[0]["number"]}

    if artifacts:
        return {"verdict": "resume", "signal": "spec-or-plan-exists"}
    return {"verdict": "first-run", "signal": "nothing-found"}


def _gh(args: list[str]):
    out = subprocess.run(["gh", *args], capture_output=True, text=True, check=True)
    return json.loads(out.stdout or "null")


def probe(issue: int, root: Path):
    """Return ``(issue_state, prs, artifacts)`` or raise on any probe error."""
    issue_state = {issue: _gh(["issue", "view", str(issue), "--json", "state"])["state"]}
    fields = "number,state,headRefName,body,isCrossRepository"
    seen: dict[int, dict] = {}
    for q in (["--search", str(issue)], ["--head", f"issue-{issue}"]):
        for pr in _gh(["pr", "list", "--state", "all", "--json", fields, *q]) or []:
            seen[pr["number"]] = pr
    return issue_state, list(seen.values()), _artifacts_exist(issue, root)


def _artifacts_exist(issue: int, root: Path) -> bool:
    needle = re.escape(f"#{issue}") + r"\b"
    for pattern in ("docs/specs/**/plans/*.md", "docs/specs/**/spec.md", "plans/*.md"):
        for f in root.glob(pattern):
            try:
                text = f.read_text(encoding="utf-8")
            except OSError:
                continue
            if re.search(needle, text):
                return True
    return False


def parse_issue(raw: str) -> int:
    token = raw.strip()
    if not re.fullmatch(r"[0-9]+", token):
        raise ValueError(f"invalid issue token: {token!r}")
    return int(token)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--issue", required=True, help="issue number")
    p.add_argument("--root", type=Path, default=Path("."))
    args = p.parse_args(argv)
    try:
        issue = parse_issue(args.issue)
    except ValueError as exc:
        p.error(str(exc))
    try:
        state, prs, artifacts = probe(issue, args.root)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as exc:
        print(json.dumps({"verdict": "probe-failed", "error": str(exc)}))
        return 0
    print(json.dumps(verdict(issue, state, prs, artifacts)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
