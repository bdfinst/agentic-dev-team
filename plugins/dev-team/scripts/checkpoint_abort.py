#!/usr/bin/env python3
"""Abort remaining checkpoint lens dispatch on a cheap-tier blocker (#2168).

``/build``'s inline review checkpoints dispatch review lenses cheap-first
(``select_lenses.py``'s ordering). When a cheap-tier lens already reports an
``error``-severity, ``high``-confidence finding, dispatching the remaining
(opus-tier) lenses for that round is very likely wasted spend — the fix loop
will re-dispatch everything anyway once the cheap-tier finding is addressed.
This module makes that abort decision, plus the small amount of pure
aggregation bookkeeping the checkpoint needs around it.

Three entry points, each reachable from the CLI in ``main`` via ``--mode``
(``abort`` is the default, for backward compatibility):

1. ``decide_abort`` (``--mode abort``, default) — the abort decision itself,
   given the cheap-tier lenses' finding JSON and the checkpoint's full
   ordered lens list.
2. ``compute_round_outcome`` (``--mode outcome``) — a pure function the
   checkpoint's outcome-reporting calls at the end of a round; it is the
   single place that guarantees an aborted round whose deferred lenses never
   re-dispatched cannot report a clean pass.
3. ``merge_findings`` (``--mode merge``) — the one piece of production
   aggregation logic this script ships: dedup-and-append, used both by
   ``/build``'s SKILL.md prose (Step 1.2) when folding re-dispatched
   deferred-lens findings back into a round's finding set, and by this
   module's own fixture equivalence test, so that test exercises real
   shipped code rather than a test-local reimplementation of merging.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# `finding_signature.py` lives under `skills/code-review/scripts/`; this
# script lives under `scripts/` — both are children of the plugin root
# (`plugins/dev-team/`). Imported (not re-typed) so `compute_round_outcome`'s
# severity floor can never silently diverge from `finding_signature.py`'s
# own `is_actionable` — see the comment on `_is_blocking_finding` below for
# the drift this closes.
_FINDING_SIGNATURE_DIR = (
    Path(__file__).resolve().parents[1] / "skills" / "code-review" / "scripts"
)
if str(_FINDING_SIGNATURE_DIR) not in sys.path:
    sys.path.insert(0, str(_FINDING_SIGNATURE_DIR))

from finding_signature import is_actionable

_HOOKS_LIB_DIR = Path(__file__).resolve().parents[1] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

from instrument_log import append_row, env_session_id  # type: ignore[import-not-found]
from stdin_guard import read_stdin_or_exit  # type: ignore[import-not-found]

# The bar this script's abort decision applies. Deliberately STRICTER than
# `skills/code-review/SKILL.md` step 6a's "Severity floor (rounds >= 2)" rule
# (`error`/`warning` findings at `high`/`medium` confidence continue that
# fix loop) — this script only fires on `error` severity AND `high`
# confidence, nothing looser. The two bars exist for different decisions:
# step 6a's floor decides whether an *already-dispatched* fix loop should
# keep iterating (continuing is cheap — the agents already ran), while this
# script decides whether to SKIP dispatching opus-tier lenses at all
# (skipping is only safe to do speculatively when the signal is as strong as
# it gets). They are intentionally different values for different purposes,
# not one constant with two names — do not extract a shared constant.
QUALIFYING_SEVERITY = "error"
QUALIFYING_CONFIDENCE = "high"

# `compute_round_outcome` filters `findings` by `finding_signature.py`'s
# `is_actionable` — the same severity floor stated once in
# `skills/code-review/SKILL.md` step 6a and restated at
# `skills/build/SKILL.md`'s round-ledger section: only a finding at
# `error`/`warning` severity AND `high`/`medium` confidence keeps a round
# from converging. Suggestion-tier and low-confidence findings are "logged,
# never chased" and must not block. This bar is deliberately looser than
# QUALIFYING_SEVERITY/QUALIFYING_CONFIDENCE above, which is a different bar
# for a different decision (see the comment on those constants) — but it is
# the SAME bar as `is_actionable`'s, so it is imported rather than
# reimplemented as a second local constant pair. A prior local copy here
# (`BLOCKING_SEVERITIES`/`BLOCKING_CONFIDENCES`) compared case-sensitively
# while `is_actionable` lowercases first, so a differently-cased
# `"Error"`/`"High"` finding kept `finding_signature`'s fix loop going while
# this script's `compute_round_outcome` reported the round clean — the two
# copies had silently drifted.


class CheckpointAbortError(ValueError):
    """Malformed cheap-tier finding input — never silently resolved into
    either an abort or a no-abort decision (see `decide_abort`)."""


def _validate_cheap_results(cheap_results) -> None:
    """Raise `CheckpointAbortError` on anything `decide_abort` cannot safely
    reason about: a non-list top level, a non-list `issues` field, a result
    missing a non-empty `agent` string, or an issue missing
    `severity`/`confidence`. Fails loud, never loose."""
    if not isinstance(cheap_results, list):
        raise CheckpointAbortError(
            "cheap-tier results must be a JSON list of "
            f"{{agent, issues}} objects, got {type(cheap_results).__name__}"
        )
    for result in cheap_results:
        if not isinstance(result, dict):
            raise CheckpointAbortError(
                f"cheap-tier result entry must be an object, got "
                f"{type(result).__name__}: {result!r}"
            )
        agent = result.get("agent")
        if not isinstance(agent, str) or not agent:
            raise CheckpointAbortError(
                f"cheap-tier result entry has a missing or empty 'agent' "
                f"field: {result!r}"
            )
        issues = result.get("issues")
        if not isinstance(issues, list):
            raise CheckpointAbortError(
                f"cheap-tier result for agent {agent!r} has a non-list "
                f"'issues' field: {issues!r}"
            )
        for issue in issues:
            if not isinstance(issue, dict):
                raise CheckpointAbortError(
                    f"cheap-tier issue for agent {agent!r} must be an "
                    f"object, got {type(issue).__name__}: {issue!r}"
                )
            if "severity" not in issue or "confidence" not in issue:
                raise CheckpointAbortError(
                    f"cheap-tier issue for agent {agent!r} is missing a "
                    f"required 'severity' or 'confidence' field: {issue!r}"
                )


def decide_abort(cheap_results: list, ordered_lenses: list) -> dict:
    """Pure abort decision.

    ``cheap_results`` — the cheap-tier lenses' finding JSON, a list of
    ``{"agent": str, "issues": [{"severity": ..., "confidence": ...}, ...]}``
    in lens-dispatch order. ``ordered_lenses`` — the checkpoint's full
    ordered lens list (``select_lenses.py``'s cheap-first output).

    Returns ``{"aborted": bool, "triggeringFinding": dict|None,
    "triggeringAgent": str|None, "deferredLenses": list[str]}``.

    Abort fires only on the first issue, in ``cheap_results`` order (each
    result's own ``issues`` list is also scanned in order), whose
    ``severity == "error"`` and ``confidence == "high"`` — the first
    qualifying finding wins when several qualify, never the last. An empty
    ``cheap_results`` never aborts (fail-open: nothing ran, nothing to gate
    on). ``deferredLenses`` is only ever non-empty when ``aborted`` is true —
    it names every lens in ``ordered_lenses`` that had not already reported
    into ``cheap_results`` (order preserved).

    Raises `CheckpointAbortError` on malformed input — never silently
    resolves to either decision.
    """
    _validate_cheap_results(cheap_results)

    triggering_finding = None
    triggering_agent = None
    for result in cheap_results:
        for issue in result["issues"]:
            if (
                issue.get("severity") == QUALIFYING_SEVERITY
                and issue.get("confidence") == QUALIFYING_CONFIDENCE
            ):
                triggering_finding = issue
                triggering_agent = result.get("agent")
                break
        if triggering_finding is not None:
            break

    if triggering_finding is None:
        return {
            "aborted": False,
            "triggeringFinding": None,
            "triggeringAgent": None,
            "deferredLenses": [],
        }

    already_ran = {result.get("agent") for result in cheap_results}
    deferred_lenses = [lens for lens in ordered_lenses if lens not in already_ran]
    return {
        "aborted": True,
        "triggeringFinding": triggering_finding,
        "triggeringAgent": triggering_agent,
        "deferredLenses": deferred_lenses,
    }


def _is_blocking_finding(finding) -> bool:
    """A finding counts toward `compute_round_outcome`'s blocked/pass verdict
    only when `finding_signature.is_actionable` says so — the identical
    severity-floor bar `skills/code-review/SKILL.md` step 6a already applies,
    imported rather than duplicated (see the comment above the constants)."""
    return isinstance(finding, dict) and is_actionable(finding)


def compute_round_outcome(aborted: bool, redispatched: bool, findings: list) -> dict:
    """Pure function the checkpoint's outcome-reporting calls at round end.

    Returns ``{"outcome": "pass"|"blocked", "reason": str|None}``.

    Note: this ``outcome`` ("pass"/"blocked") is this round's own
    cheap/opus-tier checkpoint verdict — a different vocabulary from
    ``/build`` SKILL.md sub-step 7's review-value telemetry field also named
    ``outcome`` (values ``no-op``/``fixed``/``escalated``/``skipped``). Do
    not conflate the two.

    When ``aborted`` is true and ``redispatched`` is false, always returns
    ``"blocked"`` regardless of ``findings`` (including an empty list) — the
    round cannot report a clean pass while the lenses it deferred at abort
    time never actually ran. Otherwise, ``findings`` is first filtered down
    to the ones that clear the shared severity floor
    (``finding_signature.is_actionable`` — ``error``/``warning`` severity at
    ``high``/``medium`` confidence): any such finding present ->
    ``"blocked"``; none -> ``"pass"``. Suggestion-tier and low-confidence
    findings never block on their own, matching
    ``skills/code-review/SKILL.md`` step 6a's floor.
    """
    if aborted and not redispatched:
        return {
            "outcome": "blocked",
            "reason": (
                "round aborted on a cheap-tier blocker and its deferred "
                "lenses were never re-dispatched"
            ),
        }
    blocking = [finding for finding in findings if _is_blocking_finding(finding)]
    if blocking:
        return {"outcome": "blocked", "reason": f"{len(blocking)} finding(s) remain"}
    return {"outcome": "pass", "reason": None}


## Merge-dedup identity intentionally diverges from finding_signature.py,
## deliberately not imported
#
# `_finding_key`'s `(agent, file, line, severity, message)` tuple is a
# DIFFERENT, stricter identity relation than the repo's canonical
# round-ledger relation in
# `skills/code-review/scripts/finding_signature.py`, which hashes
# `(agent, file, category, normalized message)` with `LINE_TOLERANCE = 3` —
# deliberately EXCLUDING exact line and raw message per that module's own
# docstring, because it must match a finding across review ROUNDS, where a
# fix shifts line numbers slightly.
#
# `merge_findings` solves a different problem: folding a cheap-tier
# dispatch's findings back together with a deferred-tier dispatch's findings
# from the SAME round, against an unmoved diff. A cheap/deferred split needs
# exact positional identity here — tolerating a line shift or normalizing
# the message would over-merge two textually-similar-but-distinct findings
# at different lines into one. This is an approved design decision (plan
# review, #2168), not unnoticed drift.
#
# Mirrors `skills/pr/scripts/gate_retry_state.py`'s "Design mirrors
# finding_signature.py, deliberately not imported" section — same repo
# pattern, applied to a different pair of modules. See
# `TestMergeDedupIdentityDivergence` in `test_checkpoint_abort.py` for the
# drift-awareness test pinning this relationship.
def _finding_key(finding: dict) -> tuple:
    """The dedup key `merge_findings` groups on: `(agent, file, line,
    severity, message)`."""
    return (
        finding.get("agent"),
        finding.get("file"),
        finding.get("line"),
        finding.get("severity"),
        finding.get("message"),
    )


def merge_findings(existing: list, new: list) -> list:
    """Dedupe `new` against `existing` by `(agent, file, line, severity,
    message)` and append the remainder in `new`'s original order.

    Pure, no I/O — returns a new list; never mutates either argument.
    """
    seen = {_finding_key(finding) for finding in existing}
    merged = list(existing)
    for finding in new:
        key = _finding_key(finding)
        if key in seen:
            continue
        seen.add(key)
        merged.append(finding)
    return merged


def _read_text(path_or_dash: str, flag: str) -> str:
    if path_or_dash == "-":
        return read_stdin_or_exit(flag)
    return Path(path_or_dash).read_text(encoding="utf-8")


def _validate_outcome_input(data) -> None:
    """Raise `CheckpointAbortError` on anything `--mode outcome` cannot
    safely pass to `compute_round_outcome`. Mirrors `_validate_cheap_results`'
    fails-loud style."""
    if not isinstance(data, dict):
        raise CheckpointAbortError(
            "--mode outcome input must be a JSON object with 'aborted', "
            f"'redispatched', and 'findings' keys, got {type(data).__name__}"
        )
    if not isinstance(data.get("aborted"), bool):
        raise CheckpointAbortError(
            "--mode outcome input 'aborted' must be a boolean, got "
            f"{data.get('aborted')!r}"
        )
    if not isinstance(data.get("redispatched"), bool):
        raise CheckpointAbortError(
            "--mode outcome input 'redispatched' must be a boolean, got "
            f"{data.get('redispatched')!r}"
        )
    if not isinstance(data.get("findings"), list):
        raise CheckpointAbortError(
            "--mode outcome input 'findings' must be a list, got "
            f"{data.get('findings')!r}"
        )


def _validate_merge_input(data) -> None:
    """Raise `CheckpointAbortError` on anything `--mode merge` cannot safely
    pass to `merge_findings`. Mirrors `_validate_cheap_results`' fails-loud
    style."""
    if not isinstance(data, dict):
        raise CheckpointAbortError(
            "--mode merge input must be a JSON object with 'existing' and "
            f"'new' keys, got {type(data).__name__}"
        )
    if not isinstance(data.get("existing"), list):
        raise CheckpointAbortError(
            f"--mode merge input 'existing' must be a list, got {data.get('existing')!r}"
        )
    if not isinstance(data.get("new"), list):
        raise CheckpointAbortError(
            f"--mode merge input 'new' must be a list, got {data.get('new')!r}"
        )


def _load_json_arg(
    path_or_dash: str, invalid_json_message: str, flag: str
) -> tuple[Any, int | None]:
    """Shared read-then-parse step for every `--mode`'s CLI entry point:
    read `path_or_dash` via `_read_text` (a file path or `-` for stdin),
    then `json.loads` it. Prints a formatted `checkpoint_abort.py: ...`
    error to stderr and returns `(None, 1)` on either an `OSError` (read
    failure) or a `json.JSONDecodeError` (parse failure); returns
    `(data, None)` on success. `invalid_json_message` is the full trailing
    clause after `"checkpoint_abort.py: "` for a parse failure — each
    `_run_*_mode` caller supplies its own wording (e.g. "cheap-tier results
    are not valid JSON") so this shared helper doesn't have to guess a
    caller's grammar. Extracted from three near-identical copies of this
    same 2-step scaffold (structure-review, #2168 backstop review)."""
    try:
        raw = _read_text(path_or_dash, flag)
    except OSError as exc:
        print(
            f"checkpoint_abort.py: cannot read {path_or_dash}: {exc}", file=sys.stderr
        )
        return None, 1
    try:
        return json.loads(raw), None
    except json.JSONDecodeError as exc:
        print(f"checkpoint_abort.py: {invalid_json_message}: {exc}", file=sys.stderr)
        return None, 1


def _run_abort_mode(args) -> int:
    cheap_results, err = _load_json_arg(
        args.cheap_results_from,
        "cheap-tier results are not valid JSON",
        "--cheap-results-from",
    )
    if err is not None:
        return err

    try:
        result = decide_abort(cheap_results, args.lenses)
    except CheckpointAbortError as exc:
        print(
            f"checkpoint_abort.py: malformed cheap-tier finding data: {exc}",
            file=sys.stderr,
        )
        return 1

    append_row(
        "checkpoint-aborts",
        {
            "source": "checkpoint",
            "mode": "abort",
            "aborted": result["aborted"],
            "triggering_agent": result["triggeringAgent"],
            "deferred_lenses": result["deferredLenses"],
        },
        session_id=env_session_id(),
    )
    print(json.dumps(result))
    return 0


def _run_outcome_mode(args) -> int:
    data, err = _load_json_arg(
        args.from_path, "--mode outcome input is not valid JSON", "--from"
    )
    if err is not None:
        return err

    try:
        _validate_outcome_input(data)
    except CheckpointAbortError as exc:
        print(
            f"checkpoint_abort.py: malformed --mode outcome input: {exc}",
            file=sys.stderr,
        )
        return 1

    result = compute_round_outcome(
        aborted=data["aborted"],
        redispatched=data["redispatched"],
        findings=data["findings"],
    )
    append_row(
        "checkpoint-aborts",
        {
            "source": "checkpoint",
            "mode": "outcome",
            "aborted": data["aborted"],
            "redispatched": data["redispatched"],
            "findings": len(data["findings"]),
            "blocking_findings": sum(
                1 for f in data["findings"] if _is_blocking_finding(f)
            ),
            "outcome": result["outcome"],
        },
        session_id=env_session_id(),
    )
    print(json.dumps(result))
    return 0


def _run_merge_mode(args) -> int:
    data, err = _load_json_arg(
        args.from_path, "--mode merge input is not valid JSON", "--from"
    )
    if err is not None:
        return err

    try:
        _validate_merge_input(data)
    except CheckpointAbortError as exc:
        print(
            f"checkpoint_abort.py: malformed --mode merge input: {exc}", file=sys.stderr
        )
        return 1

    merged = merge_findings(data["existing"], data["new"])
    print(json.dumps(merged))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Decide whether to abort remaining opus-tier lens dispatch for "
            "a /build checkpoint round (--mode abort, default), compute a "
            "round's pass/blocked outcome (--mode outcome), or merge "
            "deferred-lens findings back into a round's finding set "
            "(--mode merge)."
        )
    )
    parser.add_argument(
        "--mode",
        choices=("abort", "outcome", "merge"),
        default="abort",
        help=(
            "abort (default, existing behavior): decide_abort via "
            "--cheap-results-from/--lenses. outcome: compute_round_outcome "
            "via --from. merge: merge_findings via --from."
        ),
    )
    parser.add_argument(
        "--cheap-results-from",
        default="-",
        help=(
            "--mode abort only. Path to a JSON file holding the cheap-tier "
            "lens results (a list of {agent, issues: [{severity, "
            "confidence}, ...]} objects) in lens-dispatch order, or '-' for "
            "stdin (default)."
        ),
    )
    parser.add_argument(
        "--lenses",
        nargs="*",
        default=[],
        help=(
            "--mode abort only. The checkpoint's full ordered lens list "
            "(select_lenses.py's cheap-first output)."
        ),
    )
    parser.add_argument(
        "--from",
        dest="from_path",
        default="-",
        help=(
            "--mode outcome|merge only. Path to a JSON file holding the "
            "mode's input object, or '-' for stdin (default). --mode "
            "outcome expects {aborted, redispatched, findings}; --mode "
            "merge expects {existing, new}."
        ),
    )
    args = parser.parse_args(argv)

    if args.mode == "outcome":
        return _run_outcome_mode(args)
    if args.mode == "merge":
        return _run_merge_mode(args)
    return _run_abort_mode(args)


if __name__ == "__main__":
    raise SystemExit(main())
