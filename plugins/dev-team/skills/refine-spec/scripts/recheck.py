"""Re-check the findings in `validated.json` before they are rendered.

`validated.json` can be edited between validation and rendering, so the final
findings are never taken on trust: every accepted finding goes through
`finding_schema.check_finding` again against the source texts. A finding that
fails moves to the rejected list with its reason; the review is never
discarded. Fields a script can recompute are recomputed.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, NamedTuple

import finding_schema as fs
import validate_findings as vf
import workdir
from repo_reader import GitRepoReader

_FINDING_ID_RE = re.compile(r"F[1-9][0-9]{0,8}")
_MALFORMED_REJECTED = "malformed rejected entry"


class Rechecked(NamedTuple):
    """Findings that still verify, and every rejected entry with its reason.

    `spans` maps each accepted finding's id to its resolved citations.
    """

    accepted: list[dict[str, Any]]
    rejected: list[dict[str, Any]]
    spans: dict[str, tuple[fs.Span, ...]]


def _text_list(value: Any) -> list[str]:
    return list(value) if fs.is_text_list(value) else []


def _coerced_rejected(entry: Any) -> dict[str, Any]:
    """Return a rejected entry in its documented shape, whatever was stored."""
    entry = entry if isinstance(entry, dict) else {}
    reason = entry.get("reason")
    issue = entry.get("issue")
    return {
        "raised_by": _text_list(entry.get("raised_by")),
        "reason": reason if isinstance(reason, str) and reason else _MALFORMED_REJECTED,
        "issue": issue if isinstance(issue, str) else "",
        "quotes": _text_list(entry.get("quotes")),
    }


def _identity_defect(finding: Any, seen_ids: set[str]) -> str | None:
    """Return why a finding's id or raisers are unusable, or None."""
    if not isinstance(finding, dict):
        return None
    finding_id = finding.get("id")
    if not isinstance(finding_id, str) or not _FINDING_ID_RE.fullmatch(finding_id):
        return "invalid id"
    if finding_id in seen_ids:
        return f"duplicate id {finding_id}"
    raised_by = finding.get("raised_by")
    if not raised_by or not fs.is_text_list(raised_by):
        return "missing raised_by"
    return None


def _checked_list(validated: dict[str, Any], key: str) -> list[Any]:
    value = validated.get(key, [])
    if not isinstance(value, list):
        raise TypeError(f"{key} must be a JSON list")
    return value


def recheck(
    validated: dict[str, Any],
    sources: dict[str, str],
    repo_reader: fs.RepoReader | None = None,
) -> Rechecked:
    """Re-verify `validated`'s accepted findings against normalized `sources`.

    Repo citations are read through `repo_reader`; without one they fail.

    Raises `TypeError` when `accepted` or `rejected` is not a list.
    """
    accepted_in = _checked_list(validated, "accepted")
    rejected = [
        _coerced_rejected(entry) for entry in _checked_list(validated, "rejected")
    ]
    accepted: list[dict[str, Any]] = []
    spans: dict[str, tuple[fs.Span, ...]] = {}
    seen_ids: set[str] = set()
    for raw in accepted_in:
        defect = _identity_defect(raw, seen_ids)
        verdict = (
            fs.Verdict(None, defect)
            if defect
            else fs.check_finding(raw, sources, repo_reader)
        )
        if verdict.finding is None:
            raisers = _text_list(raw.get("raised_by")) if isinstance(raw, dict) else []
            rejected.append(fs.rejected_entry(raw, verdict.reason, raisers))
            continue
        seen_ids.add(verdict.finding["id"])
        accepted.append(verdict.finding)
        spans[verdict.finding["id"]] = verdict.spans
    return Rechecked(accepted, rejected, spans)


def recheck_work_dir(
    work_dir: Path | str, repo_reader: fs.RepoReader | None = None
) -> Rechecked:
    """Re-check `validated.json` in `work_dir` against its source texts.

    Repo citations are read through `repo_reader`, by default the git
    repository that holds the current directory.
    """
    reader = GitRepoReader() if repo_reader is None else repo_reader
    work_dir = Path(work_dir)
    _, texts = vf.load_source_texts(work_dir)
    validated = workdir.load_json(work_dir, workdir.VALIDATED_FILE)
    try:
        return recheck(validated, fs.normalize_sources(texts), reader)
    except TypeError as exc:
        raise vf.work_dir_error(work_dir, workdir.VALIDATED_FILE, str(exc)) from exc
