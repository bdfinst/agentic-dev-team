"""Parse `git diff --name-status` output into changed and added paths.

Shared by `/code-review`'s changed-file list and the PR-time review gate,
so both derive the lens roster's input from the same parse. Stdlib-only.
"""

from __future__ import annotations

from collections.abc import Iterable


def parse_name_status(lines: Iterable[str]) -> list[dict]:
    """Parse `git diff --name-status` lines into `[{"path", "status"}, ...]`.

    Each line is `<status>\\t<path>`, or for a rename/copy
    `<status>\\t<old-path>\\t<new-path>` — the last field is always the
    current path, which is what every consumer here cares about. `status` is
    normalized to its leading letter (`R100` -> `R`) so callers compare
    against `A`/`M`/`D`/`R`/`C` without parsing similarity percentages.
    Unparseable lines are skipped, never raised on and never guessed.
    """
    files: list[dict] = []
    for raw in lines:
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status_field = parts[0].strip()
        path = parts[-1].strip()
        if not status_field or not path:
            continue
        files.append({"path": path, "status": status_field[0]})
    return files


def evaluate(lines: Iterable[str]) -> dict:
    """Evaluate `git diff --name-status` lines into the full result dict."""
    files = parse_name_status(lines)
    return {
        "files": files,
        "added": [f["path"] for f in files if f["status"] == "A"],
    }
