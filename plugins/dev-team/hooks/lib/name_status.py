"""Parse `git diff --name-status` output into changed and added paths.

Shared by `/code-review`'s changed-file list and the PR-time review gate,
so both derive the lens roster's input from the same parse. The changed-file
list reads the line form; the gate reads `-z` output, where a path is never
quoted. Stdlib-only.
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


def parse_name_status_z(output: str) -> list[dict]:
    """Parse `git diff --name-status -z` output into the same
    `[{"path", "status"}, ...]` as `parse_name_status`.

    Each record is `<status>\\0<path>\\0`, or for a rename/copy
    `<status>\\0<old-path>\\0<new-path>\\0`; no path is quoted, so a name with
    a quote, a backslash or a tab arrives as written. A record cut short is
    skipped."""
    files: list[dict] = []
    fields = output.split("\0")
    index = 0
    while index < len(fields):
        status_field = fields[index].strip()
        index += 1
        if not status_field:
            continue
        path_count = 2 if status_field[0] in "RC" else 1
        if index + path_count > len(fields):
            break
        path = fields[index + path_count - 1]
        index += path_count
        if path:
            files.append({"path": path, "status": status_field[0]})
    return files


def _summarize(files: list[dict]) -> dict:
    return {
        "files": files,
        "added": [f["path"] for f in files if f["status"] == "A"],
    }


def evaluate(lines: Iterable[str]) -> dict:
    """Evaluate `git diff --name-status` lines into the full result dict."""
    return _summarize(parse_name_status(lines))


def evaluate_z(output: str) -> dict:
    """Evaluate `git diff --name-status -z` output into the full result dict."""
    return _summarize(parse_name_status_z(output))
