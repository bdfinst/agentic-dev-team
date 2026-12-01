"""hook_output — the one writer of what a hook tells the model.

On exit 2 Claude Code gives the model stderr as the reason for the block, so
every blocking hook writes its message there through `block()`.
`stryker_xunit_shim_guard` also keeps a local fallback `block()` for when
this module cannot be imported.

On exit 0 the model never sees plain text. A warning reaches it only as
`hookSpecificOutput.additionalContext` in one JSON object on stdout, so a hook
that warns calls `advise()` once per finding and `emit_advice()` once at the
end. A run that blocks instead appends the pending warnings to stderr.
Source: https://code.claude.com/docs/en/hooks.md

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import NamedTuple

BLOCK_EXIT_CODE = 2
_USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself."

# additionalContext must stay under this many characters.
ADVICE_CAP = 10_000
_ADVICE_DIR = "hook-advice"
# Suppression state is keyed on the session, so a week outlives any session.
_ADVICE_TTL_SECONDS = 7 * 24 * 3600


class _Finding(NamedTuple):
    event: str
    text: str
    notify_user: bool


_pending: list[_Finding] = []


def _as_text(lines: Sequence[str] | str) -> str:
    return lines if isinstance(lines, str) else "\n".join(lines)


def _cut_notice(cut_chars: int, cut_findings: int) -> str:
    return (
        f"[hook warning capped at {ADVICE_CAP} characters: {cut_chars} characters "
        f"cut, {cut_findings} finding(s) removed or shortened]"
    )


def _cap(findings: Sequence[str]) -> str:
    """Join `findings`, keeping the text under `ADVICE_CAP` characters. When the
    join is too long, whole findings are kept in order until the next one no
    longer fits beside the cut notice; that one and all after it are dropped.
    A first finding longer than the cap minus the cut notice is truncated to
    fit. A cut ends with a line that says what was cut."""
    whole = "\n".join(findings)
    if len(whole) < ADVICE_CAP:
        return whole
    # Reserve the longest the notice can be: no count exceeds the whole text.
    notice = _cut_notice(len(whole), len(findings))
    budget = ADVICE_CAP - 2 - len(notice)
    kept: list[str] = []
    used = 0
    for finding in findings:
        needed = len(finding) + (1 if kept else 0)
        if used + needed > budget:
            break
        kept.append(finding)
        used += needed
    text = "\n".join(kept) if kept else findings[0][:budget]
    cut_findings = len(findings) - len(kept)
    return f"{text}\n{_cut_notice(len(whole) - len(text), cut_findings)}"


def _payload_text(payload: Mapping[str, object] | None, key: str) -> str:
    value = (payload or {}).get(key)
    return value if isinstance(value, str) else ""


def _suppressed(
    payload: Mapping[str, object] | None, once_key: str, daily: bool
) -> bool:
    """Whether `once_key` was already delivered; records it when not. State that
    cannot be read or written never suppresses, so a warning is never lost."""
    try:
        import artifact_paths
        import atomic_state

        directory = (
            artifact_paths.memory_dir(_payload_text(payload, "cwd") or None)
            / _ADVICE_DIR
        )
        if daily:
            name = f"day-{datetime.now(timezone.utc).date().isoformat()}.json"
            entry = [once_key]
        else:
            session = _payload_text(payload, "session_id")
            name = hashlib.sha256(session.encode("utf-8")).hexdigest()[:16] + ".json"
            entry = [_payload_text(payload, "agent_id"), once_key]
        path = directory / name
        with atomic_state.locked_state(path, strict=True):
            try:
                seen = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                seen = []
            if not isinstance(seen, list):
                seen = []
            if entry in seen:
                return True
            atomic_state.purge_stale(directory, _ADVICE_TTL_SECONDS)
            atomic_state.atomic_write(path, json.dumps([*seen, entry]), fail_open=False)
    except Exception:  # noqa: BLE001, S110 - lost state must not lose the warning
        pass
    return False


def advise(
    event: str,
    lines: Sequence[str] | str,
    once_key: str | None = None,
    notify_user: bool = False,
    *,
    payload: Mapping[str, object] | None = None,
    daily: bool = False,
) -> bool:
    """Queue one finding for `emit_advice()` and return whether it was queued.

    `event` is the firing hook event. With `once_key` the finding repeats no
    more than once per session and agent id; with `daily` as well, once per
    UTC day. Both read the session id, agent id and `cwd` from `payload`.
    `notify_user` also shows the finding to the developer.
    """
    if once_key is not None and _suppressed(payload, once_key, daily):
        return False
    _pending.append(_Finding(event, _as_text(lines), notify_user))
    return True


def emit_json(payload: Mapping[str, object]) -> None:
    """Write `payload` to stdout as the one JSON object of this hook run."""
    sys.stdout.write(json.dumps(payload) + "\n")


def emit_advice() -> None:
    """Write the queued findings as one hook JSON object, or nothing when none
    are queued. Only a finding for the user sets `systemMessage`."""
    findings = list(_pending)
    _pending.clear()
    if not findings:
        return
    output: dict[str, object] = {
        "hookSpecificOutput": {
            "hookEventName": findings[0].event,
            "additionalContext": _cap([f.text for f in findings]),
        }
    }
    for_user = [f.text for f in findings if f.notify_user]
    if for_user:
        output["systemMessage"] = _cap(for_user)
    emit_json(output)


def block(
    lines: Sequence[str] | str, stdout: bool = True, user_remedy: bool = False
) -> int:
    """Write the block message to stderr, and to stdout when `stdout`, then
    return the blocking exit code.

    A sequence is written one line per item. A single string is an already
    formatted message and is written verbatim. `user_remedy` marks a message
    that names a way to lift the guard: stderr then ends by telling the model
    to ask the user. Pending findings follow on stderr only, so stdout stays
    the block message. Write errors propagate to the caller.
    """
    message = (
        lines if isinstance(lines, str) else "".join(f"{line}\n" for line in lines)
    )
    reason = message
    if user_remedy:
        separator = "" if message.endswith("\n") else "\n"
        reason = f"{message}{separator}{_USER_REMEDY_LINE}\n"
    if _pending:
        separator = "" if reason.endswith("\n") else "\n"
        reason = f"{reason}{separator}{_cap([f.text for f in _pending])}\n"
        _pending.clear()
    sys.stderr.write(reason)
    if stdout:
        sys.stdout.write(message)
    return BLOCK_EXIT_CODE
