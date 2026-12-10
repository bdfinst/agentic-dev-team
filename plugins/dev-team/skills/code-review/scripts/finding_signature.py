#!/usr/bin/env python3
"""Finding identity across review rounds — the round ledger (#1625).

`/code-review`'s fix loop has an iteration cap but no notion of finding
*identity* across rounds: nothing can tell "this round found the same problem
again" from "this round found something genuinely new", so nothing can detect
that the loop is churning. #1619's case study ran 9 dispatch rounds over ~4
files, several of them re-verifying fixes to defects the previous round's fix
had introduced.

This module mirrors `/build`'s failure-signature dead-end detection (#864) —
the same normalize / compare / terminate pattern, applied to review findings —
and is the single shared implementation for both `/code-review`'s step 6a
loop and `/build`'s inline checkpoint loops.

## Why the line number is not inside the hash

The design sketch describes the signature as a tuple including a
"line-bucket ±3". A hashed bucket (`line // 7`) is *not* the same relation:
two reports of the same finding at lines 6 and 7 land in different buckets
and would read as two distinct findings, which is exactly the false-new
result the severity floor and loop-until-dry rules must not get. Proximity
is not an equivalence relation, so it cannot be folded into a hash without
introducing boundary artifacts.

So `signature()` hashes the *stable* identity — agent, file, category,
and the normalized message — and the line is carried alongside it in
`FindingKey`. `same_finding()` then applies the true ±`LINE_TOLERANCE`
proximity test. Callers that want one hashable key for set membership use
`FindingKey.signature`; callers deciding new-vs-carried use
`match_carried()`, which is the one that respects the tolerance.

## Message normalization

Volatile text is stripped before hashing so a finding re-reported after an
unrelated fix keeps its identity:

- line/column references (`:120:4`, `line 120`, `L120`)
- ISO-8601 timestamps
- hex digests of 7+ chars (commit shas, content hashes)
- quoted spans (`'x'`, `"x"`, `` `x` ``) — an identifier the fix renamed must
  not read as a different finding
- whitespace runs and letter case

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

# Reach the sibling verdicts.py regardless of cwd or sys.path mode.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from verdicts import VERDICT_REFUTED

_HOOKS_LIB_DIR = Path(__file__).resolve().parents[3] / "hooks" / "lib"

#: Two reports of the same normalized finding within this many lines of each
#: other are the same finding. Fixes shift line numbers slightly; a finding
#: that moved further than this is treated as new, which is the conservative
#: direction (an extra round is cheaper than terminating on an unfixed defect).
LINE_TOLERANCE = 3

#: Severities that justify another fix-dispatch round from round 2 onward.
ACTIONABLE_SEVERITIES = frozenset({"error", "warning"})

#: Confidences that justify another fix-dispatch round from round 2 onward.
ACTIONABLE_CONFIDENCES = frozenset({"high", "medium"})

#: The last dispatch round (initial panel + fix-loop rounds) the loop may use.
#: A finding that still clears the severity floor in that round escalates to a
#: human with the round ledger as evidence; a round with none converges.
MAX_ROUNDS = 4

#: A round's `reason`: the loop ended because no new actionable finding was left.
REASON_CONVERGED = "converged"

#: A round's `reason`: the loop hit `MAX_ROUNDS` with a finding still actionable.
REASON_ROUND_CAP = "round-cap"

_TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?")
_LINE_REF_RE = re.compile(
    r"(?::\d+(?::\d+)?\b)|(?:\bl(?:ine)?s?\.?\s*\d+(?:\s*[-,]\s*\d+)*)", re.IGNORECASE
)
_HEX_RE = re.compile(r"\b[0-9a-f]{7,}\b", re.IGNORECASE)
_QUOTED_RE = re.compile(r"`[^`]*`|\"[^\"]*\"|'[^']*'")
_NUMBER_RE = re.compile(r"\b\d+\b")
_WS_RE = re.compile(r"\s+")


class FindingKey(NamedTuple):
    """A finding's identity: a stable hash plus the line it was reported at.

    `signature` is hashable and stable across rounds; `line` is compared with
    `LINE_TOLERANCE` rather than folded into the hash (see module docstring).
    """

    signature: str
    line: int


def normalize_message(message: str) -> str:
    """Strip volatile text from a finding message so the same problem hashes
    identically after a fix shifts lines or renames an identifier.

    Order matters: timestamps and hex digests are removed before the bare
    number sweep, so a sha or a date can't leave stray digit fragments behind.
    """
    text = str(message or "")
    text = _TIMESTAMP_RE.sub(" ", text)
    text = _HEX_RE.sub(" ", text)
    text = _QUOTED_RE.sub(" ", text)
    text = _LINE_REF_RE.sub(" ", text)
    text = _NUMBER_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text)
    return text.strip().lower()


def normalize_path(value) -> str:
    """A path with forward slashes and no leading ``./``; empty for no path."""
    text = str(value or "").replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def finding_agent(finding: dict) -> str:
    """The reporting agent's name: `agent` (the aggregated/flattened finding
    shape `consolidate.py` produces) falling back to `agentName` (the raw
    per-agent-result field name). Shared by `signature()` below and by
    `render_tiered_findings.py`'s finding-id scheme (#2170) — the same
    fallback, one place, so a future field-name change can't silently
    desync the two."""
    return str(finding.get("agent") or finding.get("agentName") or "")


def finding_category(finding: dict) -> str:
    """The taxonomy tag for this finding: `category` -> `smell` -> `rule` ->
    `ruleId`, first truthy wins (see `signature()`'s docstring for why each
    fallback exists). Shared by `signature()` below and by
    `render_tiered_findings.py`'s finding-id scheme (#2170)."""
    return str(
        finding.get("category")
        or finding.get("smell")
        or finding.get("rule")
        or finding.get("ruleId")
        or ""
    )


def signature(finding: dict) -> str:
    """Stable identity hash for one finding: agent, file, category, and the
    normalized message. Deliberately excludes the line number.

    `category` is the canonical taxonomy field (#1639) — settled on `category`
    rather than `rule` because that is what the three agents on this contract
    already emitting one (`security-review`, `ai-provenance-review`,
    `spec-compliance-review`) already spell it as, so no existing agent needed
    to migrate. `rule` and `ruleId` remain accepted fallbacks for a finding
    shaped by a future agent or an external tool that uses the more
    conventional linter-rule name — never required, never the preferred
    spelling to emit.

    `smell` is also accepted (#1692): `test-smell-review` carries its
    taxonomy in a `smell` field per `review-agent-output-contract.md`'s
    "Documented per-agent extensions" section, not `category`/`rule`/
    `ruleId`. Without this fallback every `test-smell-review` finding hashed
    with an empty taxonomy segment, risking false "carried" collisions
    between genuinely different smells whose normalized messages happen to
    be similar within `same_finding()`'s line-proximity window. It sits
    between `category` and `rule` in the fallback chain — after the
    genuinely canonical field, before the linter-style fallbacks.
    """
    agent = finding_agent(finding)
    path = normalize_path(finding.get("file"))
    category = finding_category(finding)
    message = normalize_message(finding.get("message"))
    payload = f"{agent.lower()}\x1f{path}\x1f{category.lower()}\x1f{message}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_line_number(value) -> bool:
    """True for a usable 1-based-or-zero line number: an ``int`` that is not
    a ``bool`` and is not negative."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def finding_key(finding: dict) -> FindingKey:
    """`FindingKey` for one finding. A missing/unusable line becomes `0`,
    which still compares correctly (two line-less reports of the same
    normalized finding are within tolerance of each other)."""
    line = finding.get("line")
    return FindingKey(signature(finding), line if is_line_number(line) else 0)


def same_finding(a: FindingKey, b: FindingKey, tolerance: int = LINE_TOLERANCE) -> bool:
    """True when two keys denote the same finding: identical stable hash and
    lines within `tolerance`."""
    return a.signature == b.signature and abs(a.line - b.line) <= tolerance


def match_carried(key: FindingKey, prior_keys, tolerance: int = LINE_TOLERANCE):
    """Return the prior key this finding carries forward from, or `None` when
    it is genuinely new."""
    for prior in prior_keys:
        candidate = prior if isinstance(prior, FindingKey) else FindingKey(*prior)
        if same_finding(key, candidate, tolerance):
            return candidate
    return None


def is_actionable(finding: dict, *, honor_verdict: bool = False) -> bool:
    """The severity floor (rounds >= 2): only error/warning findings at
    high/medium confidence justify another fix-dispatch round.

    Round 1 keeps `/code-review` step 5b's existing actionability table
    unchanged — this predicate governs round 2 onward only, where the
    question is "does this finding justify paying for another round?" rather
    than "should this be fixed at all?". A suggestion-tier finding from a
    later round is still recorded and still written to `corrections/`; it
    just never triggers a re-dispatch.

    With `honor_verdict`, a finding marked `verdict: "REFUTED"` is never
    actionable, whatever its severity or confidence. Pass it only for findings
    from an aggregate `refute_pass.py apply` produced: that is the only writer
    of `verdict`, and it drops every `verdict` an agent supplied. Without it a
    `verdict` is ignored, so an agent cannot hide its own finding by emitting
    one. A finding with no `verdict` is judged on severity and confidence alone.
    """
    if honor_verdict and finding.get("verdict") == VERDICT_REFUTED:
        return False
    severity = str(finding.get("severity", "")).lower()
    confidence = str(finding.get("confidence", "")).lower()
    return severity in ACTIONABLE_SEVERITIES and confidence in ACTIONABLE_CONFIDENCES


def classify_round(
    findings, prior_keys, round_number: int, *, honor_verdict: bool = False
) -> dict:
    """Split one round's findings into new / carried, and decide whether the
    loop continues.

    Returns a dict with:
      `new`, `carried`      — finding lists
      `new_keys`            — `[[signature, line], ...]` for the durable ledger
      `all_keys`            — every key seen through this round (for the next call)
      `actionable_new`      — new findings clearing the severity floor
      `terminate`           — True when the loop must stop
      `reason`              — `converged` | `round-cap` | `null` (continue)

    Termination rules, first match wins (issue #1625 design item 3):

    1. **Hard round cap** — `round_number >= MAX_ROUNDS` with a finding, new or
       carried, that clears the severity floor escalates to a human with the
       ledger as evidence. A last round with none has nothing to escalate, so
       it falls through to rule 2.
    2. **Loop-until-dry** — a round producing zero *new-signature* findings
       that clear the severity floor is converged. Carried signatures that
       survived a fix attempt are already handled by the existing "same
       issues persist -> escalate" exit, so they are not a reason to continue
       here.
    3. Otherwise the loop continues.

    With `honor_verdict` (see `is_actionable`), a finding marked
    `verdict: "REFUTED"` is skipped: it is not new, not carried, and leaves no
    key in the ledger. A later round that reports the same finding without a
    REFUTED verdict therefore counts it as new, so a wrong refutation cannot
    hide a real defect from the loop. Without it a `verdict` is ignored.

    Round 1 never terminates on rule 2 with findings outstanding: its
    actionability is step 5b's table, not this severity floor. Callers pass
    `round_number=1` for the initial panel and it is treated as continuing
    whenever any finding is actionable under either definition.
    """
    prior = [p if isinstance(p, FindingKey) else FindingKey(*p) for p in prior_keys]
    new, carried = [], []
    keys_this_round = []
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        if honor_verdict and finding.get("verdict") == VERDICT_REFUTED:
            continue
        key = finding_key(finding)
        keys_this_round.append(key)
        if match_carried(key, prior) is None:
            new.append(finding)
        else:
            carried.append(finding)

    actionable_new = [f for f in new if is_actionable(f, honor_verdict=honor_verdict)]

    has_actionable_finding = bool(actionable_new) or any(
        is_actionable(f, honor_verdict=honor_verdict) for f in carried
    )

    if round_number >= MAX_ROUNDS and has_actionable_finding:
        terminate, reason = True, REASON_ROUND_CAP
    elif not actionable_new:
        terminate, reason = True, REASON_CONVERGED
    else:
        terminate, reason = False, None

    seen = list(prior)
    for key in keys_this_round:
        if match_carried(key, seen) is None:
            seen.append(key)

    return {
        "round": round_number,
        "new": new,
        "carried": carried,
        "new_keys": [list(finding_key(f)) for f in new],
        "all_keys": [list(k) for k in seen],
        "actionable_new": actionable_new,
        "terminate": terminate,
        "reason": reason,
    }


#: A stored ledger older than this is discarded rather than reused. A review
#: run does not legitimately span a day; a state file that old is abandoned
#: residue, and reusing it would suppress genuinely-new findings as "carried"
#: against signatures from unrelated work.
STATE_TTL_SECONDS = 24 * 60 * 60


#: How the ledger stores its timestamps.
_ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

#: Why `_load_state` discarded a stored ledger (`ledger_reset` in the CLI's
#: output).
RESET_EXPLICIT = "explicit-reset"
RESET_NEW_RUN = "new-run-round-1"
RESET_UNREADABLE = "unreadable-state"
RESET_READ_ERROR = "read-error"
RESET_RUN_ID_MISMATCH = "run-id-mismatch"
RESET_STALE = "stale-state"

#: Any round after the first resumes a stored ledger.
_RESUMING_ROUND = 2

#: A last round before this one never entered the fix loop.
_FIRST_FIX_LOOP_ROUND = 2


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime(_ISO_FORMAT)


def _age_seconds(iso: str, now=None) -> float | None:
    """Seconds from `iso` to `now` (default: the current time); `None` when
    `iso` is not a ledger timestamp."""
    try:
        stamp = datetime.strptime(iso, _ISO_FORMAT).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return ((now or datetime.now(timezone.utc)) - stamp).total_seconds()


def _empty_state() -> dict:
    return {"rounds": [], "all_keys": [], "run_id": None, "started_at": None}


def _load_state(state_path, run_id, round_number: int, force_reset: bool, now=None):
    """Load the durable ledger, discarding it when it belongs to a different
    run. Returns `(state, reset_reason)`; `reset_reason` is `None` when a
    stored ledger was legitimately resumed.

    Four reset triggers, in precedence order — each one exists because
    reusing the ledger in that situation would silently misclassify a genuinely
    new finding as "carried" (suppressing a round that should have run) or
    inflate the round counter toward the cap on unrelated history:

    1. `--reset` — explicit.
    2. **Round 1** — the initial panel *is* the start of a new run by
       definition. This is the common case and needs no caller bookkeeping:
       `/code-review` always calls round 1 first, so an abandoned ledger from
       a previous review can never leak into the next one. `/continue`
       resuming mid-loop calls round >= 2 and correctly resumes.
    3. **`run_id` mismatch** — the stored ledger was built for a different
       changeset. Catches a resume that legitimately starts at round >= 2 but
       against different targets.
    4. **Staleness** — `STATE_TTL_SECONDS` since the run started.

    Fails toward a reset: an unreadable or malformed state file starts fresh
    rather than propagating a half-parsed ledger. Starting fresh only ever
    costs an extra round; reusing a wrong ledger silently skips one.
    """
    if state_path is None or not state_path.is_file():
        return _empty_state(), None

    if force_reset:
        return _empty_state(), RESET_EXPLICIT
    if round_number <= 1:
        return _empty_state(), RESET_NEW_RUN

    try:
        stored = json.loads(state_path.read_text("utf-8"))
    except OSError:
        return _empty_state(), RESET_READ_ERROR
    except ValueError:
        return _empty_state(), RESET_UNREADABLE
    if not isinstance(stored, dict):
        return _empty_state(), RESET_UNREADABLE

    if run_id is not None and stored.get("run_id") != run_id:
        return _empty_state(), RESET_RUN_ID_MISMATCH

    age = _age_seconds(stored.get("started_at"), now)
    if age is not None and age >= STATE_TTL_SECONDS:
        return _empty_state(), RESET_STALE

    stored.setdefault("rounds", [])
    stored.setdefault("all_keys", [])
    return stored, None


class RoundOutcome(NamedTuple):
    """How a review's round ledger ended, as `last_round_outcome` reads it.

    `found` is False when no usable ledger exists for this run id: it is
    absent, malformed, empty, stale, or built for another changeset. Then
    `reason` and `round_number` are `None`, and `other_changeset` says whether
    the ledger was skipped because it belongs to another run id. When `found`
    is True, `reason` is the last round's `reason` (`None` while the loop was
    still running) and `round_number` is that round's number.
    """

    found: bool
    reason: str | None
    round_number: int | None
    other_changeset: bool

    def escalation_cause(self) -> str | None:
        """Why the review escalated, as a phrase for a refusal, or `None` when
        it did not: no usable ledger, a converged loop, or a review that stopped
        at round 1 (report-only, never in the fix loop).

        A last round with no `reason` and no round number cannot be shown to
        have stayed in round 1, so it counts as an unfinished fix loop."""
        if not self.found or self.reason == REASON_CONVERGED:
            return None
        position = f" at round {self.round_number}" if self.round_number else ""
        if self.reason == REASON_ROUND_CAP:
            return f"round cap reached{position}"
        if self.reason is None:
            entered_fix_loop = (
                self.round_number is None or self.round_number >= _FIRST_FIX_LOOP_ROUND
            )
            return f"fix loop unfinished{position}" if entered_fix_loop else None
        return f"fix loop ended with {self.reason}{position}"


def last_round_outcome(state_path, run_id, *, now=None) -> RoundOutcome:
    """Read the last round of the ledger at `state_path` for `run_id`, without
    writing. A ledger counts only when `_load_state` would resume it: the same
    run id and under `STATE_TTL_SECONDS` old at `now` (default: the current
    time). A malformed ledger, one with no rounds, and one whose `started_at`
    is missing, unparseable or in the future all count as no evidence: with no
    usable start time its age is unknown, and an unknown age must not refuse a
    review forever.

    Raises `OSError` when the file exists but cannot be read: it may hold a
    round cap."""
    state, reset_reason = _load_state(
        state_path, run_id, _RESUMING_ROUND, force_reset=False, now=now
    )
    if reset_reason == RESET_READ_ERROR:
        raise OSError(f"{state_path} exists but cannot be read")
    no_evidence = RoundOutcome(False, None, None, reset_reason == RESET_RUN_ID_MISMATCH)
    if reset_reason is not None:
        return no_evidence
    age = _age_seconds(state.get("started_at"), now)
    if age is None or age < 0:
        return no_evidence
    rounds = state.get("rounds")
    if not isinstance(rounds, list) or not rounds:
        return no_evidence
    last = rounds[-1]
    if not isinstance(last, dict):
        return no_evidence
    round_number = last.get("round")
    return RoundOutcome(
        True,
        last.get("reason"),
        round_number if is_line_number(round_number) else None,
        False,
    )


def _project_path(raw: str) -> Path:
    """`raw` as a path; a relative one is taken from the project root, the
    directory `write_pr_review_gate.py` reads the ledger from, so running from
    a subdirectory writes the same file."""
    path = Path(raw)
    if path.is_absolute():
        return path
    if str(_HOOKS_LIB_DIR) not in sys.path:
        sys.path.append(str(_HOOKS_LIB_DIR))
    import artifact_paths  # type: ignore[import-not-found]

    return artifact_paths.project_root(start=Path.cwd()) / path


def _read_stdin(flag: str) -> str:
    """Read stdin through the guard. Imported here so the library functions
    stay stdlib-only for importers that never read stdin."""
    if str(_HOOKS_LIB_DIR) not in sys.path:
        sys.path.append(str(_HOOKS_LIB_DIR))
    from stdin_guard import read_stdin_or_exit  # type: ignore[import-not-found]

    return read_stdin_or_exit(flag)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Classify one review round's findings against the prior rounds' ledger."
    )
    parser.add_argument("--round", type=int, required=True, dest="round_number")
    parser.add_argument(
        "--findings",
        default="-",
        help="Path to this round's findings JSON; '-' for stdin",
    )
    parser.add_argument(
        "--state",
        default=None,
        help="Path to the durable round-ledger state file (read + rewritten in place)",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        dest="run_id",
        help=(
            "Stable identity for this review run (e.g. the digest of the sorted "
            "target-file list). A stored ledger with a different run_id belongs "
            "to another changeset and is discarded rather than reused."
        ),
    )
    parser.add_argument(
        "--deep-applied",
        action="store_true",
        help=(
            "The findings come from an aggregate `refute_pass.py apply` "
            "produced: honor a REFUTED `verdict`. Without it every `verdict` "
            "is ignored."
        ),
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Discard any stored ledger and start a fresh run.",
    )
    args = parser.parse_args(argv)
    if args.run_id == "":
        # An empty id would match any other changeset stored with an empty id.
        parser.error("--run-id is empty: the command that computes it failed")

    raw = (
        _read_stdin("--findings")
        if args.findings == "-"
        else Path(args.findings).read_text("utf-8")
    )
    data = json.loads(raw) if raw.strip() else []
    if isinstance(data, dict):
        data = data.get("findings", [])

    state_path = _project_path(args.state) if args.state else None
    state, reset_reason = _load_state(
        state_path, args.run_id, args.round_number, args.reset
    )

    result = classify_round(
        data,
        state.get("all_keys", []),
        args.round_number,
        honor_verdict=args.deep_applied,
    )

    if state_path is not None:
        state["all_keys"] = result["all_keys"]
        state["run_id"] = args.run_id
        # `setdefault` is wrong here: `_empty_state()` seeds an explicit None,
        # which setdefault would preserve — leaving every fresh run with no
        # start time and so permanently exempt from the staleness TTL.
        if not state.get("started_at"):
            state["started_at"] = _now_iso()
        state["updated_at"] = _now_iso()
        state.setdefault("rounds", []).append(
            {
                "round": result["round"],
                "new": len(result["new"]),
                "carried": len(result["carried"]),
                "actionable_new": len(result["actionable_new"]),
                "terminate": result["terminate"],
                "reason": result["reason"],
            }
        )
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(
                json.dumps(state, indent=2, sort_keys=True) + "\n", "utf-8"
            )
        except OSError as exc:
            sys.stderr.write(
                f"[finding_signature] could not write {state_path}: {exc}\n"
            )

    print(
        json.dumps(
            {
                "round": result["round"],
                "new": len(result["new"]),
                "carried": len(result["carried"]),
                "actionable_new": len(result["actionable_new"]),
                "ledger_reset": reset_reason,
                "terminate": result["terminate"],
                "reason": result["reason"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
