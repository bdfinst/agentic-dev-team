"""Turn a panelist's raw result into a status; pure, no I/O.

A panelist leaves up to three texts: `.out` (its raw output), `.err` (an error
message, or exactly `timeout`), and `.skip` (why the skill did not dispatch
it). `panel_status` maps them to one `PanelStatus`: `ran` with the parsed
findings, `skipped` with a reason, or `failed` with a reason.

An output is a JSON object, bare or inside exactly one `json` or unlabeled
code fence. The object is either `{"findings": [...]}` or a skip envelope
`{"skipped": true, "reason": "..."}`.
"""

from __future__ import annotations

import json
import re
from typing import Any, NamedTuple

RAN = "ran"
SKIPPED = "skipped"
FAILED = "failed"

TIMEOUT = "timeout"
UNPARSEABLE = "unparseable output"
MISSING_FINDINGS = "missing findings"
SKIP_WITH_FINDINGS = "skipped envelope carries findings"
SKIP_WITHOUT_REASON = "skipped envelope has no reason"

_FENCE_LABELS = ("", "json")
_FENCE_RE = re.compile(
    r"^[ \t]*```[ \t]*([\w-]*)[ \t]*\n(.*?)^[ \t]*```[ \t]*(?:\n|\Z)",
    re.MULTILINE | re.DOTALL,
)


class PanelStatus(NamedTuple):
    """One panelist's status; `findings` is set only when it ran."""

    status: str
    reason: str | None
    findings: list[Any] | None


def _failed(reason: str) -> PanelStatus:
    return PanelStatus(FAILED, reason, None)


def _loads(text: str) -> Any:
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError(UNPARSEABLE) from exc


def parse_output(text: str) -> Any:
    """Parse a panelist's output; raise `ValueError` when it is not usable.

    Bare JSON wins. Otherwise the text must hold exactly one code fence, labeled
    `json` or unlabeled, and its body must be JSON; prose around it is ignored.
    """
    try:
        return _loads(text.strip())
    except ValueError:
        pass
    fences = _FENCE_RE.findall(text.replace("\r\n", "\n"))
    if len(fences) != 1 or fences[0][0].lower() not in _FENCE_LABELS:
        raise ValueError(UNPARSEABLE)
    return _loads(fences[0][1])


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _status_of_envelope(envelope: Any) -> PanelStatus:
    if not isinstance(envelope, dict):
        return _failed(UNPARSEABLE)
    findings = envelope.get("findings")
    if envelope.get("skipped"):
        if findings:
            return _failed(SKIP_WITH_FINDINGS)
        reason = _text(envelope.get("reason")) or _text(envelope.get("skipped"))
        return (
            PanelStatus(SKIPPED, reason, None)
            if reason
            else _failed(SKIP_WITHOUT_REASON)
        )
    if not isinstance(findings, list):
        return _failed(MISSING_FINDINGS)
    return PanelStatus(RAN, None, findings)


def panel_status(
    output: str | None, error: str | None, skip: str | None
) -> PanelStatus | None:
    """Map a panelist's `.out`, `.err`, and `.skip` text to its status.

    An error fails the panelist even when output exists. Otherwise output wins
    over a skip reason. Returns None when the panelist left nothing: the roster
    then decides whether that means `not run`.
    """
    if error is not None:
        message = _one_line(error)
        return _failed(TIMEOUT if message == TIMEOUT else f"error: {message}")
    if output is not None:
        try:
            envelope = parse_output(output)
        except ValueError:
            return _failed(UNPARSEABLE)
        return _status_of_envelope(envelope)
    reason = _one_line(skip or "")
    return PanelStatus(SKIPPED, reason, None) if reason else None
