"""Re-check the findings in `validated.json` before they are rendered.

`validated.json` can be edited between validation and rendering, so the final
findings are never taken on trust: every accepted finding goes through
`finding_schema.check_finding` again against the source texts and the
repository. A finding that fails moves to the rejected list with its reason;
the review is never discarded. Fields a script can recompute are recomputed.
Overlap groups are recomputed only to apply the merge decisions;
`validated.json` keeps the groups it already holds.

Consolidation records its decisions in `merges.json`:

- `merges`: `{"merged_from": ["F1", "F2"]}` joins findings of one overlap group.
- `kept_separate`: `{"findings": ["F1", "F2"], "reason": "..."}` keeps a group's
  findings apart; the reason must not be blank.
- `completions`: `{"id": "F3", "issue": "...", ...}` supplies the content fields
  of an adapted gherkin-critic finding, which awaits completion. Only the
  content fields apply. A finding with no completion is rejected as `not
  completed`; a completed one is checked in full.

A merge is a selection, never new text. The strictest finding (one requiring
stakeholder input before an inferable one; ties go to the lowest id number)
keeps its content and id. The citations and raisers of every merged finding are
combined, in id order. A citation repeating the normalized text of an earlier one
in the same source or file is dropped. The merged result is checked again.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from pathlib import Path
from typing import Any, NamedTuple

import finding_schema as fs
import validate_findings as vf
import workdir
from repo_reader import GitRepoReader

_FINDING_ID_RE = re.compile(r"F[1-9][0-9]{0,8}")
_MALFORMED_REJECTED = "malformed rejected entry"
_MALFORMED_MERGE = "malformed merge"
_MALFORMED_COMPLETION = "malformed completion"
_NOT_COMPLETED = "not completed"
_COMPLETION_UNKNOWN = "completion names unknown finding {finding_id}"
_COMPLETION_DUPLICATE = "duplicate completion for {finding_id}"
_COMPLETION_NOT_AWAITED = "completion for {finding_id} does not await completion"
_MERGE_TOO_SMALL = "merge has fewer than two findings"
_MERGE_UNKNOWN = "merge names unknown finding {finding_id}"
_MERGE_ACROSS_GROUPS = "merge spans overlap groups"

Held = dict[str, tuple[dict[str, Any], tuple[fs.Span, ...]]]


class Rechecked(NamedTuple):
    """Findings that still verify, and every rejected entry with its reason.

    `spans` maps each accepted finding's id to its resolved citations.
    `undecided_groups` counts overlap groups with neither a valid merge nor a
    kept-separate decision that gives a reason.
    """

    accepted: list[dict[str, Any]]
    rejected: list[dict[str, Any]]
    spans: dict[str, tuple[fs.Span, ...]]
    undecided_groups: int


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


def _identity_defect(finding: Any, seen_ids: Collection[str]) -> str | None:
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


def _decisions(merges: dict[str, Any] | None, key: str) -> list[Any]:
    """Return the decision list `key` of `merges`; anything else reads as empty."""
    value = (merges or {}).get(key, [])
    return value if isinstance(value, list) else []


def _text_id(raw: Any) -> str | None:
    """Return a finding's id when it is text; a stored id may be any JSON value."""
    finding_id = raw.get("id") if isinstance(raw, dict) else None
    return finding_id if isinstance(finding_id, str) else None


def _awaits_completion(raw: Any) -> bool:
    return isinstance(raw, dict) and bool(raw.get("needs_completion"))


def _completions_by_id(
    entries: list[Any], accepted_in: list[Any], rejected: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Pick the completion that applies to each finding awaiting one.

    A completion that cannot apply goes to `rejected` with its reason; the
    first completion of a finding wins.
    """
    awaiting = {_text_id(raw) for raw in accepted_in if _awaits_completion(raw)}
    known = {_text_id(raw) for raw in accepted_in}
    by_id: dict[str, dict[str, Any]] = {}
    for entry in entries:
        finding_id = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(finding_id, str):
            reason = _MALFORMED_COMPLETION
        elif finding_id in by_id:
            reason = _COMPLETION_DUPLICATE.format(finding_id=finding_id)
        elif finding_id not in known:
            reason = _COMPLETION_UNKNOWN.format(finding_id=finding_id)
        elif finding_id not in awaiting:
            reason = _COMPLETION_NOT_AWAITED.format(finding_id=finding_id)
        else:
            by_id[finding_id] = entry
            continue
        subject = f"Completion of {finding_id}" if isinstance(finding_id, str) else ""
        rejected.append(_decision_rejection(reason, subject))
    return by_id


def _completed(
    accepted_in: list[Any],
    completions: list[Any],
    rejected: list[dict[str, Any]],
) -> list[Any]:
    """Apply each completion to the finding it completes.

    A finding that awaits completion and has none is rejected as not completed.
    The flag never survives: a completed finding is a finding like any other.
    """
    by_id = _completions_by_id(completions, accepted_in, rejected)
    result = []
    for raw in accepted_in:
        if not (isinstance(raw, dict) and "needs_completion" in raw):
            result.append(raw)
            continue
        finding = {k: v for k, v in raw.items() if k != "needs_completion"}
        if _awaits_completion(raw):
            entry = by_id.get(_text_id(raw) or "")
            if entry is None:
                rejected.append(
                    fs.rejected_entry(
                        raw, _NOT_COMPLETED, _text_list(raw.get("raised_by"))
                    )
                )
                continue
            finding.update(
                {name: entry[name] for name in fs.CONTENT_FIELDS if name in entry}
            )
        result.append(finding)
    return result


def _verified(
    accepted_in: list[Any],
    sources: dict[str, str],
    repo_reader: fs.RepoReader | None,
    rejected: list[dict[str, Any]],
) -> Held:
    """Check each accepted finding again; failures go to `rejected`."""
    held: Held = {}
    for raw in accepted_in:
        defect = _identity_defect(raw, held.keys())
        verdict = (
            fs.Verdict(None, defect)
            if defect
            else fs.check_finding(raw, sources, repo_reader)
        )
        if verdict.finding is None:
            raisers = _text_list(raw.get("raised_by")) if isinstance(raw, dict) else []
            rejected.append(fs.rejected_entry(raw, verdict.reason, raisers))
            continue
        held[verdict.finding["id"]] = (verdict.finding, verdict.spans)
    return held


def _citation_key(citation: dict[str, Any]) -> tuple[str, str, str]:
    """Identify a citation by where it points and its normalized quote."""
    if fs.is_repo_citation(citation):
        where = ("repo", citation["path"])
    else:
        where = ("source", citation["source"])
    return (*where, fs.normalize(citation["quote"], markdown=where[0] != "repo"))


def _unique_citations(citations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    unique = []
    for citation in citations:
        key = _citation_key(citation)
        if key not in seen:
            seen.add(key)
            unique.append(citation)
    return unique


def _merged_finding(members: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the strictest member with every member's citations and raisers."""
    ordered = sorted(members, key=fs.finding_number)
    primary = min(
        ordered,
        key=lambda finding: (
            finding["classification"]["class"] != fs.STAKEHOLDER_INPUT,
            fs.finding_number(finding),
        ),
    )
    return {
        **primary,
        "citations": _unique_citations(
            citation for finding in ordered for citation in finding["citations"]
        ),
        "raised_by": list(
            dict.fromkeys(name for finding in ordered for name in finding["raised_by"])
        ),
    }


def _decision_rejection(reason: str, subject: str) -> dict[str, Any]:
    """Describe a refused consolidation decision; `subject` says what it concerned."""
    return {"raised_by": [], "reason": reason, "issue": subject, "quotes": []}


def _merge_rejection(reason: str, ids: list[str]) -> dict[str, Any]:
    subject = f"Merge of {', '.join(ids)}" if ids else ""
    return _decision_rejection(reason, subject)


def _merge_defect(ids: list[str], held: Held, group_of: dict[str, int]) -> str | None:
    """Return why a merge of `ids` is not allowed, or None."""
    if len(ids) < 2:
        return _MERGE_TOO_SMALL
    for finding_id in ids:
        if finding_id not in held:
            return _MERGE_UNKNOWN.format(finding_id=finding_id)
    groups = {group_of.get(finding_id) for finding_id in ids}
    if len(groups) != 1 or None in groups:
        return _MERGE_ACROSS_GROUPS
    return None


def _apply_merge(
    entry: Any,
    held: Held,
    group_of: dict[str, int],
    sources: dict[str, str],
    repo_reader: fs.RepoReader | None,
) -> tuple[int | None, dict[str, Any] | None]:
    """Apply one merge entry to `held`.

    Returns the overlap group the merge decided and None, or None and the
    rejected entry. A rejected merge leaves `held` as it was.
    """
    ids = entry.get("merged_from") if isinstance(entry, dict) else None
    if not fs.is_text_list(ids):
        return None, _merge_rejection(_MALFORMED_MERGE, [])
    ids = list(dict.fromkeys(ids))
    defect = _merge_defect(ids, held, group_of)
    if defect is not None:
        return None, _merge_rejection(defect, ids)
    merged = _merged_finding([held[finding_id][0] for finding_id in ids])
    verdict = fs.check_finding(merged, sources, repo_reader)
    if verdict.finding is None:
        return None, _merge_rejection(verdict.reason or _MALFORMED_MERGE, ids)
    held[merged["id"]] = (verdict.finding, verdict.spans)
    for finding_id in ids:
        if finding_id != merged["id"]:
            del held[finding_id]
    return group_of[ids[0]], None


def _kept_separate_group(entry: Any, group_of: dict[str, int]) -> int | None:
    """Return the overlap group a kept-separate decision covers, or None.

    A decision counts when it names at least two findings of one group and
    gives a reason that is not blank.
    """
    if not isinstance(entry, dict):
        return None
    reason, ids = entry.get("reason"), entry.get("findings")
    if not (isinstance(reason, str) and reason.strip() and fs.is_text_list(ids)):
        return None
    named = set(ids)
    groups = {group_of.get(finding_id) for finding_id in named}
    if len(named) < 2 or len(groups) != 1 or None in groups:
        return None
    return groups.pop()


def recheck(
    validated: dict[str, Any],
    sources: dict[str, str],
    merges: dict[str, Any] | None = None,
    repo_reader: fs.RepoReader | None = None,
) -> Rechecked:
    """Re-verify `validated`'s accepted findings against normalized `sources`.

    `merges` holds the consolidation decisions (`merges.json`). Repo citations
    are read through `repo_reader`; without one they fail.

    Raises `TypeError` when `accepted` or `rejected` is not a list.
    """
    accepted_in = _checked_list(validated, "accepted")
    rejected = [
        _coerced_rejected(entry) for entry in _checked_list(validated, "rejected")
    ]
    accepted_in = _completed(accepted_in, _decisions(merges, "completions"), rejected)
    held = _verified(accepted_in, sources, repo_reader, rejected)
    groups = fs.overlap_groups(list(held.values()))
    group_of = {
        finding_id: index for index, group in enumerate(groups) for finding_id in group
    }
    decided: set[int] = set()
    for entry in _decisions(merges, "merges"):
        group, rejection = _apply_merge(entry, held, group_of, sources, repo_reader)
        if rejection is not None:
            rejected.append(rejection)
        if group is not None:
            decided.add(group)
    for entry in _decisions(merges, "kept_separate"):
        group = _kept_separate_group(entry, group_of)
        if group is not None:
            decided.add(group)
    return Rechecked(
        [finding for finding, _ in held.values()],
        rejected,
        {finding_id: spans for finding_id, (_, spans) in held.items()},
        len(groups) - len(decided),
    )


def recheck_work_dir(
    work_dir: Path | str, repo_reader: fs.RepoReader | None = None
) -> Rechecked:
    """Re-check `validated.json` in `work_dir` against its source texts.

    Consolidation decisions come from `merges.json`. Repo citations are read
    through `repo_reader`, by default the git repository that holds the
    current directory.
    """
    reader = GitRepoReader() if repo_reader is None else repo_reader
    work_dir = Path(work_dir)
    _, texts = vf.load_source_texts(work_dir)
    validated = workdir.load_json(work_dir, workdir.VALIDATED_FILE)
    merges = workdir.load_json(work_dir, workdir.MERGES_FILE)
    try:
        return recheck(validated, fs.normalize_sources(texts), merges, reader)
    except TypeError as exc:
        raise vf.work_dir_error(work_dir, workdir.VALIDATED_FILE, str(exc)) from exc
