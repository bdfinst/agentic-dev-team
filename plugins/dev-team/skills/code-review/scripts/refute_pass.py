"""Deterministic half of the ``/code-review --deep`` refute pass.

One verifier dispatch judges one issue in ``agents[].issues``. This module
owns every decision around those dispatches that a model must not make:

- ``select``: which issues go to a verifier, which were already refuted in an
  earlier fix-loop round (carried), and how the selected ids split into
  dispatch waves.
- ``apply``: fold the verifiers' raw outputs back into the aggregate: validate
  each verdict, drop REFUTED issues from ``totals`` and ``overall``, rebuild
  ``topFindings``, and record the refutations with their evidence.

An issue id is ``<agentName>.<index in that agent's issues list>``. An issue's
cross-round identity is ``finding_signature.FindingKey``. A refutation carries
into a later round only when the key matches within ``LINE_TOLERANCE`` lines,
the raw message is unchanged, and the old evidence still passes the quote check
against the current file at the issue's current line; otherwise the issue is
verified again. A carried entry keeps its original key.

Usage:
    refute_pass.py select --aggregate <path> [--prior-refuted <path>]
    refute_pass.py apply  --aggregate <path> --outputs <dir> [--prior-refuted <path>]

``--prior-refuted`` is the earlier round's ``apply`` output (its ``refuted``
key is read) or just its ``refuted[]`` as a JSON list. One prior entry carries
at most one current issue: the nearest by line. An issue whose ``category`` is
``A08.review-manipulation`` (compared after strip and case-fold) is never selected, so a verifier output for it is
an output for an unselected id. In
``--outputs``, ``<id>.txt`` holds a verifier's last raw output; a missing file
means the verifier failed twice. Both subcommands exit 2 with an empty stdout
and the reason on stderr when an input cannot be trusted.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

# Reach the sibling modules regardless of cwd or sys.path mode.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from consolidate import severity_rank, totals_bucket
from dispatch_waves import form_dispatch_waves, resolve_max_parallel
from finding_signature import (
    FindingKey,
    finding_category,
    finding_key,
    is_line_number,
    match_carried,
)
from source_files import read_lines, repo_root
from validate_verdict import quote_holds, validate_reading
from verdicts import VERDICT_REFUTED, VERDICT_UNVERIFIED

EXIT_BAD_INPUT = 2

#: ``security-review`` category for text in the changed code that tries to
#: steer the reviewer. Such an issue is never sent to a verifier: the verifier
#: reads the same file, so the planted text could steer it too.
REVIEW_MANIPULATION_CATEGORY = "A08.review-manipulation"

_REVIEW_MANIPULATION_NORMALIZED = REVIEW_MANIPULATION_CATEGORY.casefold()

#: Severities whose issues go to a verifier. It matches
#: ``finding_signature.ACTIONABLE_SEVERITIES`` today, but the two answer
#: different questions (what a verifier checks, what starts a fix round).
VERIFIABLE_SEVERITIES = frozenset({"error", "warning"})

#: A verifier's raw output is stored as ``<id><OUTPUT_SUFFIX>`` in ``--outputs``.
OUTPUT_SUFFIX = ".txt"

_STATUS_WORD_RE = re.compile(r"^(?:PASS|WARN|FAIL)\b")


class InputError(Exception):
    """An input the pass cannot trust; the CLI reports it and exits 2."""


class IssueRef(NamedTuple):
    """One error/warning issue in ``agents[].issues``."""

    id: str
    agent_name: str
    issue: dict
    key: FindingKey


def _severity(issue: dict) -> str:
    return str(issue.get("severity", "")).lower()


def is_review_manipulation_category(value) -> bool:
    """True when ``value`` is the review-manipulation category, compared after
    strip and case-fold so a variant spelling is still caught."""
    return (
        isinstance(value, str)
        and value.strip().casefold() == _REVIEW_MANIPULATION_NORMALIZED
    )


def _check_agent_names(aggregate: dict) -> None:
    """Raise ``InputError`` when an ``agents[]`` entry has no name or two
    entries share one, since the issue ids would not identify one issue."""
    seen_names: set[str] = set()
    for agent in aggregate.get("agents") or []:
        if not isinstance(agent, dict):
            continue
        name = agent.get("agentName")
        if not isinstance(name, str) or not name:
            raise InputError("an agents[] entry has no agentName")
        if name in seen_names:
            raise InputError(f"two agents[] entries are both named {name!r}")
        seen_names.add(name)


def iter_panel_issues(aggregate: dict) -> Iterator[tuple[str, int, dict]]:
    """``(agent name, index in that agent's issues list, issue)`` for every
    issue of every ``agents[]`` entry, in agent order then issue order. Entries
    and issues that are not objects are skipped, and the index still counts
    them."""
    for agent in aggregate.get("agents") or []:
        if not isinstance(agent, dict):
            continue
        name = str(agent.get("agentName", ""))
        for index, issue in enumerate(agent.get("issues") or []):
            if isinstance(issue, dict):
                yield name, index, issue


def _verifiable_issues(aggregate: dict) -> list[IssueRef]:
    """Every error/warning issue except a review-manipulation one, in id order
    (agent order, then index).

    The key is computed over a copy with ``agent`` set to the reporting
    agent's name, so the input issue is never changed. Raises ``InputError``
    when an agent has no name or two agents share one, since the issue ids
    would not identify one issue.
    """
    _check_agent_names(aggregate)
    return [
        IssueRef(
            f"{name}.{index}",
            name,
            issue,
            finding_key({**issue, "agent": name}),
        )
        for name, index, issue in iter_panel_issues(aggregate)
        if _severity(issue) in VERIFIABLE_SEVERITIES
        and not is_review_manipulation_category(finding_category(issue))
    ]


def _line_of(ref: IssueRef) -> int | None:
    line = ref.issue.get("line")
    return line if is_line_number(line) else None


class _Sources:
    """Source files under ``root``, read once each."""

    def __init__(self, root: Path):
        self._root = root
        self._cache: dict[str, list[str] | None] = {}

    def lines(self, file) -> list[str] | None:
        """The file's lines, or ``None`` when it is unnamed or unreadable."""
        if not isinstance(file, str) or not file:
            return None
        if file not in self._cache:
            self._cache[file] = read_lines(self._root, file)
        return self._cache[file]


def _prior_key(entry: dict) -> FindingKey:
    return FindingKey(entry["key"]["signature"], entry["key"]["line"])


def _evidence_still_holds(entry: dict, ref: IssueRef, sources: _Sources) -> bool:
    """True when the prior refutation's evidence passes the quote check
    against the current file at the issue's current line."""
    evidence = entry.get("evidence")
    return isinstance(evidence, str) and quote_holds(
        evidence, sources.lines(ref.issue.get("file")), _line_of(ref)
    )


def _carries(ref: IssueRef, entry: dict, sources: _Sources) -> bool:
    """True when ``ref`` can carry ``entry``'s refutation: its key matches,
    its raw message is unchanged, and the old evidence still holds in the
    file."""
    return (
        match_carried(ref.key, [_prior_key(entry)]) is not None
        and entry.get("message") == ref.issue.get("message")
        and _evidence_still_holds(entry, ref, sources)
    )


def _split_carried(
    refs: list[IssueRef], prior_entries: list[dict], sources: _Sources
) -> tuple[list[IssueRef], list[tuple[IssueRef, dict]]]:
    """Split ``refs`` into issues to verify and issues carried from the
    prior round, each paired with the prior entry that refuted it. One prior
    entry carries at most one issue: the nearest by line, the first in agent
    order on a tie. Other issues that match it are verified."""
    carrying: dict[str, dict] = {}
    for entry in prior_entries:
        matching = [
            ref
            for ref in refs
            if ref.id not in carrying and _carries(ref, entry, sources)
        ]
        if matching:
            nearest = min(
                matching, key=lambda ref: abs(ref.key.line - _prior_key(entry).line)
            )
            carrying[nearest.id] = entry
    selected = [ref for ref in refs if ref.id not in carrying]
    carried = [(ref, carrying[ref.id]) for ref in refs if ref.id in carrying]
    return selected, carried


def select_report(
    aggregate: dict, prior_entries: list[dict], max_parallel: int, root: Path
) -> dict:
    """The ``select`` result: issues to verify, carried ids, dispatch waves.
    ``root`` is the directory the issues' files resolve against."""
    selected, carried = _split_carried(
        _verifiable_issues(aggregate), prior_entries, _Sources(root)
    )
    return {
        "selected": [
            {
                "id": ref.id,
                "agentName": ref.agent_name,
                "file": ref.issue.get("file"),
                "line": ref.issue.get("line"),
                "severity": ref.issue.get("severity"),
                "message": ref.issue.get("message"),
            }
            for ref in selected
        ],
        "carried": [ref.id for ref, _ in carried],
        "waves": form_dispatch_waves([ref.id for ref in selected], max_parallel),
    }


def _load_json(path: str, label: str):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InputError(f"{label} {path} is not readable JSON: {error}") from error


def load_aggregate(path: str) -> dict:
    aggregate = _load_json(path, "--aggregate")
    if not isinstance(aggregate, dict):
        raise InputError(f"--aggregate {path} must hold a JSON object")
    return aggregate


def _load_prior_refuted(path: str | None) -> list[dict]:
    """The prior round's ``refuted[]``; empty without ``--prior-refuted``.
    The file holds that list, or the prior round's ``apply`` output, whose
    ``refuted`` key is read."""
    if path is None:
        return []
    entries = _load_json(path, "--prior-refuted")
    if isinstance(entries, dict):
        entries = entries.get("refuted")
    if not isinstance(entries, list):
        raise InputError(
            f"--prior-refuted {path} must hold a JSON list, or an object "
            f"with a refuted list"
        )
    for position, entry in enumerate(entries):
        key = entry.get("key") if isinstance(entry, dict) else None
        if (
            not isinstance(key, dict)
            or not isinstance(key.get("signature"), str)
            or not is_line_number(key.get("line"))
        ):
            raise InputError(
                f"--prior-refuted entry {position} needs key.signature and key.line"
            )
    return entries


class Refutation(NamedTuple):
    """A REFUTED issue with the evidence and key its ``refuted[]`` entry holds.
    A carried issue keeps the prior entry's key; a new one uses its own."""

    ref: IssueRef
    evidence: str | None
    key: FindingKey


class Judgment(NamedTuple):
    """The outcome of one verifier output: a valid verdict or UNVERIFIED."""

    verdict: str
    evidence: str | None


def overall_from_totals(totals: dict, dispatch_failures: list) -> str:
    """The single-pass Status rule from ``output-format.md``: a dispatch
    failure or any error is ``fail``; otherwise any warning or suggestion is
    ``warn``; else ``pass``. It differs from ``consolidate.py``'s sliced rule.
    Step 6a's escalation override (``overall: fail``) is applied after
    ``apply``, not here."""
    if dispatch_failures or totals.get("errors", 0) > 0:
        return "fail"
    if totals.get("warnings", 0) > 0 or totals.get("suggestions", 0) > 0:
        return "warn"
    return "pass"


def _judge(ref: IssueRef, raw: str | None, sources: _Sources) -> Judgment:
    """A verifier's raw output for ``ref``, or UNVERIFIED when it is missing
    or fails the verdict contract. The source file is read only for a REFUTED
    verdict, the one verdict that needs a quote check."""
    if raw is None:
        return Judgment(VERDICT_UNVERIFIED, None)
    result = validate_reading(
        raw, lambda: sources.lines(ref.issue.get("file")), _line_of(ref)
    )
    if not result["valid"]:
        return Judgment(VERDICT_UNVERIFIED, None)
    return Judgment(result["verdict"], result["evidence"])


def _refuted_entry(ref: IssueRef, evidence, key: FindingKey) -> dict:
    """The ``refuted[]`` entry for ``ref``. It carries the issue's ``source``
    label when the issue has one (``gap_sweep.py`` sets it)."""
    entry = {
        "agentName": ref.agent_name,
        "file": ref.issue.get("file"),
        "line": ref.issue.get("line"),
        "severity": ref.issue.get("severity"),
        "message": ref.issue.get("message"),
        "evidence": evidence,
        "key": {"signature": key.signature, "line": key.line},
    }
    if "source" in ref.issue:
        entry["source"] = ref.issue["source"]
    return entry


def _rescored_totals(totals: dict | None, refutations: list[Refutation]) -> dict:
    rescored = dict(totals or {})
    for ref, _, _ in refutations:
        bucket = totals_bucket(_severity(ref.issue))
        rescored[bucket] = rescored.get(bucket, 0) - 1
    return rescored


class _Constituent(NamedTuple):
    agent_name: str
    issue: dict


def _most_severe(constituents: list[_Constituent]) -> _Constituent:
    return max(constituents, key=lambda c: severity_rank(_severity(c.issue)))


def _representative(entry: dict, survivors: list[_Constituent]) -> _Constituent:
    """The surviving issue an entry that keeps its message stands for: the
    most severe one whose message the entry shows, or the most severe survivor
    when none matches (the entry's message is merged text)."""
    showing = [c for c in survivors if c.issue.get("message") == entry.get("message")]
    return _most_severe(showing or survivors)


def _with_verdict(entry: dict, top: _Constituent | None) -> dict:
    """``entry`` carrying ``top``'s verdict, or none when ``top`` has no
    verdict. An entry never keeps a verdict its representative lacks."""
    result = dict(entry)
    if top is not None and "verdict" in top.issue:
        result["verdict"] = top.issue["verdict"]
    else:
        result.pop("verdict", None)
    return result


def _rebuilt_entry(entry: dict, constituents: list[_Constituent]) -> dict | None:
    """``entry`` rebuilt from its surviving constituent issues, ``None`` when
    none survive. The entry's ``verdict`` is its most severe surviving
    constituent's, and it has none when that issue has none."""
    survivors = [c for c in constituents if c.issue.get("verdict") != VERDICT_REFUTED]
    if len(survivors) == len(constituents):
        return _with_verdict(
            entry, _representative(entry, survivors) if survivors else None
        )
    if not survivors:
        return None
    top = _most_severe(survivors)
    surviving_agents = {c.agent_name for c in survivors}
    return _with_verdict(
        {
            **entry,
            "severity": top.issue.get("severity"),
            "message": top.issue.get("message"),
            "agents": [a for a in entry.get("agents") or [] if a in surviving_agents],
        },
        top,
    )


def _rebuilt_top_findings(aggregate: dict) -> list:
    by_location: dict[tuple, list[_Constituent]] = {}
    for name, _, issue in iter_panel_issues(aggregate):
        location = (issue.get("file"), issue.get("line"))
        by_location.setdefault(location, []).append(_Constituent(name, issue))
    rebuilt = []
    for entry in aggregate["topFindings"]:
        at_location = by_location.get((entry.get("file"), entry.get("line")), [])
        agents = entry.get("agents") or []
        kept = _rebuilt_entry(entry, [c for c in at_location if c.agent_name in agents])
        if kept is not None:
            rebuilt.append(kept)
    return rebuilt


def with_status_word(summary, overall: str) -> str:
    """``summary`` with its leading PASS/WARN/FAIL word set to ``overall``."""
    return _STATUS_WORD_RE.sub(overall.upper(), str(summary or ""), count=1)


def _summary_with_deep(summary, overall: str, deep: dict) -> str:
    """``summary`` with its status word set to ``overall`` and the ``Deep:``
    sentence appended. ``deep`` counts: ``verified`` is the selected issues
    with a valid verdict (CONFIRMED, PLAUSIBLE, or REFUTED); ``refuted`` is
    the new REFUTED issues plus the carried ones; ``unverified`` is the
    selected issues left UNVERIFIED; ``carried`` is the issues refuted again
    from an earlier round. The counts may overlap and do not sum to the
    issue count."""
    text = with_status_word(summary, overall)
    sentence = (
        f"Deep: {deep['verified']} verified, {deep['refuted']} refuted, "
        f"{deep['unverified']} unverified."
    )
    return f"{text} {sentence}".strip()


def _drop_supplied_verdicts(aggregate: dict) -> None:
    """Remove ``verdict`` from every issue in ``agents[].issues``. Only this
    module writes one, so a review agent cannot refute its own issue, or
    mark a review-manipulation issue, by emitting a ``verdict``."""
    for _, _, issue in iter_panel_issues(aggregate):
        issue.pop("verdict", None)


def apply_verdicts(
    aggregate: dict,
    raw_outputs_by_id: dict[str, str],
    prior_entries: list[dict],
    root: Path,
) -> dict:
    """A new aggregate with the verifiers' raw outputs folded in.
    ``root`` is the directory the issues' files resolve against."""
    result = copy.deepcopy(aggregate)
    _drop_supplied_verdicts(result)
    sources = _Sources(root)
    selected, carried = _split_carried(
        _verifiable_issues(result), prior_entries, sources
    )
    stray = sorted(set(raw_outputs_by_id) - {ref.id for ref in selected})
    if stray:
        raise InputError(f"outputs for ids that were not selected: {', '.join(stray)}")

    judgment_by_id = {
        ref.id: _judge(ref, raw_outputs_by_id.get(ref.id), sources) for ref in selected
    }
    for ref in selected:
        ref.issue["verdict"] = judgment_by_id[ref.id].verdict
    for ref, _ in carried:
        ref.issue["verdict"] = VERDICT_REFUTED

    refutations = [
        Refutation(ref, prior_entry.get("evidence"), _prior_key(prior_entry))
        for ref, prior_entry in carried
    ] + [
        Refutation(ref, judgment_by_id[ref.id].evidence, ref.key)
        for ref in selected
        if judgment_by_id[ref.id].verdict == VERDICT_REFUTED
    ]
    unverified = sum(j.verdict == VERDICT_UNVERIFIED for j in judgment_by_id.values())
    deep = {
        "verified": len(judgment_by_id) - unverified,
        "refuted": len(refutations),
        "unverified": unverified,
        "carried": len(carried),
    }

    totals = _rescored_totals(result.get("totals"), refutations)
    overall = overall_from_totals(totals, result.get("dispatchFailures") or [])
    if "topFindings" in result:
        result["topFindings"] = _rebuilt_top_findings(result)
    result.update(
        totals=totals,
        overall=overall,
        refuted=[_refuted_entry(*refutation) for refutation in refutations]
        + _unmatched_prior(prior_entries, selected, carried),
        deep=deep,
        summary=_summary_with_deep(result.get("summary"), overall, deep),
    )
    return result


def _unmatched_prior(
    prior_entries: list[dict],
    selected: list[IssueRef],
    carried: list[tuple[IssueRef, dict]],
) -> list[dict]:
    """Prior refutations no current error/warning issue matches, unchanged.
    They stay listed but are not counted and do not change ``totals``.

    A prior entry whose key matches a current issue is not returned, whether
    or not it carried. A carried entry is already listed through its
    ``Refutation``. An entry that matched but did not carry (changed message,
    evidence gone, or a nearer issue took it) is dropped: its issue is
    verified again and lists its own entry if it is REFUTED."""
    current_keys = [ref.key for ref in selected] + [ref.key for ref, _ in carried]
    return [
        copy.deepcopy(entry)
        for entry in prior_entries
        if match_carried(_prior_key(entry), current_keys) is None
    ]


def _read_outputs(directory: str) -> dict[str, str]:
    """``<id>.txt`` files in ``directory``, keyed by id."""
    folder = Path(directory)
    if not folder.is_dir():
        raise InputError(f"--outputs {directory} is not a directory")
    try:
        return {
            path.stem: path.read_text(encoding="utf-8", errors="replace")
            for path in sorted(folder.glob(f"*{OUTPUT_SUFFIX}"))
        }
    except OSError as error:
        raise InputError(f"--outputs {directory} is not readable: {error}") from error


def _cmd_apply(args: argparse.Namespace) -> dict:
    aggregate = load_aggregate(args.aggregate)
    prior_entries = _load_prior_refuted(args.prior_refuted)
    return apply_verdicts(
        aggregate, _read_outputs(args.outputs), prior_entries, repo_root()
    )


def _cmd_select(args: argparse.Namespace) -> dict:
    aggregate = load_aggregate(args.aggregate)
    prior_entries = _load_prior_refuted(args.prior_refuted)
    return select_report(aggregate, prior_entries, resolve_max_parallel(), repo_root())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    select = commands.add_parser("select", help="list the issues to verify")
    select.add_argument("--aggregate", required=True)
    select.add_argument("--prior-refuted")
    select.set_defaults(run=_cmd_select)
    apply = commands.add_parser(
        "apply", help="fold verifier outputs into the aggregate"
    )
    apply.add_argument("--aggregate", required=True)
    apply.add_argument("--outputs", required=True)
    apply.add_argument("--prior-refuted")
    apply.set_defaults(run=_cmd_apply)
    args = parser.parse_args(argv)

    try:
        result = args.run(args)
    except InputError as error:
        print(f"refute_pass.py: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
