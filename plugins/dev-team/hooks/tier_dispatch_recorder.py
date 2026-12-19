#!/usr/bin/env python3
"""hooks/tier_dispatch_recorder.py — SubagentStop dispatch recorder for model-tier escalation.

## Contract (docs/python-hook-contract.md)

    Input : SubagentStop JSON on stdin (`transcript_path`, `agent_id`, `cwd`)
    Output: one recorder row in `.claude/metrics/model-tiers.jsonl`, written
        through `scripts/lib/tier_log.py` (which owns the schema):
        `dispatch_key`, `failed_calls`, `edits_by_file`, `no_change_turns`.
        The log sits under the git toplevel of the payload `cwd` (else `cwd`),
        the root `escalate_tier.py` resolves, so `decide` reads these rows.
    Posture: advisory and fail-open. A dispatch whose first turn carries no
        `TIER_KEY_MARKER_PREFIX` line is not a tier-escalated dispatch: write
        nothing, without reading past the first row that carries a `message`
        (leading `attachment` rows are skipped). A missing or unreadable
        transcript, or any error, writes nothing and exits 0. A truncated
        last line is skipped; the readable lines still count.

## Counts

- `failed_calls`: tool calls that failed or were malformed. A call fails when
  its `tool_result` carries `is_error`. A call is malformed when its `tool_use`
  block has a non-object `input`. Each call counts once.
- `edits_by_file`: for each file an edit tool (`EDIT_TOOLS`) touched, how many
  times.
- `no_change_turns`: assistant turns that made no edit-tool call. One API
  request can span several rows; rows sharing a `requestId` (else
  `message.id`) are one turn.

The dispatch key (`<run_id>:<agent>:<n>`) is the value `escalate_tier.py
decide` prints; the dispatching skill writes it into the dispatch prompt as a
line `Tier dispatch key: <key>`.

Stdlib-only. See ADR 0014, ADR 0015.
"""

from __future__ import annotations

import sys
from pathlib import Path

_HOOK_DIR = Path(__file__).resolve().parent
_LIB_DIR = _HOOK_DIR / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it

    def guarded(main, hook, on_error=None):
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error


import subagent_transcript  # type: ignore[import-not-found]

_PLUGIN_SCRIPTS_DIR = _HOOK_DIR.parent / "scripts"
for _p in (_PLUGIN_SCRIPTS_DIR, _PLUGIN_SCRIPTS_DIR / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tier_log  # type: ignore[import-not-found]
from session_log.records import iter_file_records  # type: ignore[import-not-found]
from session_log.signals import EDIT_TOOLS  # type: ignore[import-not-found]
from stdin_json import read_stdin_json, resolve_cwd  # type: ignore[import-not-found]

TIER_KEY_MARKER_PREFIX = "Tier dispatch key: "


def dispatch_key(first_turn_text: str | None) -> str | None:
    """The key on the dispatch prompt's marker line, or None when the marker is
    absent or its value is not a dispatch key."""
    for line in (first_turn_text or "").splitlines():
        marker_at = line.find(TIER_KEY_MARKER_PREFIX)
        if marker_at != -1:
            key = line[marker_at + len(TIER_KEY_MARKER_PREFIX) :].strip()
            return key if tier_log.parse_dispatch_key(key) else None
    return None


def _content_blocks(record: dict) -> list[dict]:
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict)]


def _turn_key(record: dict, index: int):
    """One API request spans several transcript rows, so a turn is keyed by
    `requestId`, else `message.id`; a row with neither is its own turn."""
    message = record.get("message")
    message_id = message.get("id") if isinstance(message, dict) else None
    return record.get("requestId") or message_id or ("row", index)


def _edited_path(tool_input: dict) -> str | None:
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    return path if isinstance(path, str) and path else None


def _tally_block(
    block: dict, call_fallback: tuple, failed: set, edits_by_file: dict[str, int]
) -> bool:
    """Count one content block into `failed` and `edits_by_file`; whether it was
    an edit-tool call."""
    kind = block.get("type")
    if kind == "tool_result" and block.get("is_error"):
        failed.add(block.get("tool_use_id") or call_fallback)
    elif kind == "tool_use":
        if not isinstance(block.get("input"), dict):
            failed.add(block.get("id") or call_fallback)
        elif block.get("name") in EDIT_TOOLS:
            path = _edited_path(block["input"])
            if path is not None:
                edits_by_file[path] = edits_by_file.get(path, 0) + 1
            return True
    return False


def count_dispatch(records: list[dict]) -> dict:
    """The three counts for one dispatch's transcript rows."""
    failed: set = set()
    edits_by_file: dict[str, int] = {}
    turns: dict = {}  # turn key -> whether any row of the turn edited
    for index, record in enumerate(records):
        turn = _turn_key(record, index) if record.get("type") == "assistant" else None
        if turn is not None:
            turns.setdefault(turn, False)
        for position, block in enumerate(_content_blocks(record)):
            fallback = ("row", index, position)
            if (
                _tally_block(block, fallback, failed, edits_by_file)
                and turn is not None
            ):
                turns[turn] = True
    return {
        "failed_calls": len(failed),
        "edits_by_file": edits_by_file,
        "no_change_turns": sum(1 for edited in turns.values() if not edited),
    }


def _first_record(path: Path) -> dict | None:
    """The first JSON-object row of `path` that carries a `message`, read
    without loading the rest. Rows with no `message` (the `attachment` rows
    Claude Code writes before the prompt) are skipped."""
    for row in iter_file_records(path):
        if isinstance(row, dict) and isinstance(row.get("message"), dict):
            return row
    return None


def record_dispatch(payload: dict) -> None:
    """Write one recorder row, or nothing. Never raises past the caller's guard."""
    transcript_path = payload.get("transcript_path")
    if not isinstance(transcript_path, str) or not transcript_path:
        return
    transcript = subagent_transcript.resolve_subagent_transcript(
        Path(transcript_path), payload.get("agent_id")
    )
    first = _first_record(transcript)
    if first is None:
        return
    key = dispatch_key(subagent_transcript.first_turn_text([first]))
    if key is None:
        return
    records = subagent_transcript.read_transcript_records(transcript)
    if not records:
        return
    tier_log.append_row(
        tier_log.resolve_root(cwd=resolve_cwd(payload)),
        {"dispatch_key": key, **count_dispatch(records)},
    )


def main() -> int:
    record_dispatch(read_stdin_json() or {})
    return 0


if __name__ == "__main__":
    sys.exit(guarded(main, "tier_dispatch_recorder", on_error=0))
