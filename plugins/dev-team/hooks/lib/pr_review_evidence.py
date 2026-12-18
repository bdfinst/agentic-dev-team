"""pr_review_evidence — the PR review gate's evidence check, shared.

Decides whether the dispatch ledger proves a complete, recent review of one
branch diff. Two callers apply this one rule: the PR hook
(`hooks/pre_pr_review.py`) when `gh pr create` runs, and
`skills/code-review/scripts/write_pr_review_gate.py` before it writes the gate
file. Neither loads the other.

- `read_gate_inputs(cwd)`: the branch's current branch-diff hash and its
  `BranchDiff`, read-only; `None` when either cannot be determined.
- `prepare_gate(cwd)`: that state plus the gate-file path, as a
  `PreparedGate`; `None` when any of them cannot be determined.
- `evidence_verdict(current_hash, cwd, diff)`: the ledger half of the decision,
  as a `GateVerdict`.

Every failure is a rejecting verdict or `None`, never a pass. Messages carry no
bypass hint: the bypass belongs to the hook, which appends it.

Stdlib-only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

import artifact_paths
import review_gate_hash
from branch_diff import BranchDiff, git_diff_runner, read_branch_diff
from pre_commit_doc_classifier import is_doc_only_changeset
from review_gate_corroboration import evaluate as evaluate_dispatch_ledger
from review_roster_coverage import missing_lenses, roster_for

# Recency window: how far back before the evaluation a genuine review-agent
# dispatch still counts as corroborating evidence. Anchored on NOW, not on a
# gate file's mtime.
WINDOW_SECONDS = 1800

# Separates "no dispatch at all" (stale / different-content / missing
# messages) from "some dispatch". Roster coverage, not this floor, decides
# whether the panel was complete. Raising it above 1 would send a short panel
# to the no-dispatch messages.
_MIN_DISTINCT_DISPATCHES = 1

_NO_DISPATCH_MESSAGE = (
    f"BLOCKED: No genuine review-agent dispatch found in the last "
    f"{WINDOW_SECONDS}s — run /dev-team:code-review (scoped to this branch's diff "
    f"vs. its base) before opening a PR.\n"
)

_STALE_MESSAGE = (
    f"BLOCKED: Review-agent dispatch evidence found but outside the "
    f"{WINDOW_SECONDS}s window — run /dev-team:code-review again before opening a "
    "PR.\n"
)

_DIFFERENT_CONTENT_MESSAGE = (
    "BLOCKED: Review-agent dispatch evidence found, but for different "
    "branch-diff content (the branch changed since that review) — run "
    "/dev-team:code-review again before opening a PR.\n"
)

_READ_FAILURE_MESSAGE = (
    "BLOCKED: Could not read the dispatch ledger "
    "(.claude/metrics/boundary-events.jsonl) — check hook registration; "
    "this is an infra problem, not evidence that no review happened.\n"
)

_REGISTRY_READ_FAILURE_MESSAGE = (
    "BLOCKED: Could not read the registered review-agent set — cannot "
    "prove no dispatch failure exists for this content; this is an infra "
    "problem, not evidence that no review happened.\n"
)

_ROSTER_UNRESOLVABLE_MESSAGE = (
    "BLOCKED: Could not compute the lens roster for this branch diff — "
    "cannot prove every required review lens ran; this is an infra "
    "problem, not evidence that no review happened.\n"
)


def _missing_lenses_message(missing: list[str]) -> str:
    return (
        f"BLOCKED: Review lenses required for this branch diff were not "
        f"dispatched: {', '.join(missing)}. A partial panel does not open "
        "the PR gate — run /dev-team:code-review, which dispatches the roster "
        "required_roster.py computes for this diff, before opening a PR. "
        "Under DEV_TEAM_REVIEW_ENGINE=vet, /vet's partition reviewers cover "
        "the lenses vet has cards for; dispatch any other lens named here.\n"
    )


def _dispatch_failure_message(agents: frozenset) -> str:
    names = ", ".join(sorted(agents)) or "an unnamed review agent"
    return (
        f"BLOCKED: Dispatch failure recorded for {names} — this is a "
        "dispatch/infra failure, not a code-review finding.\n"
        "\n"
        "Run /dev-team:code-review again against this same, unchanged branch diff — "
        "a clean rerun clears this block.\n"
    )


class GateVerdict:
    __slots__ = ("matched_rule", "message", "passed")

    def __init__(self, passed: bool, message: str = "", matched_rule: str = "") -> None:
        self.passed = passed
        self.message = message
        self.matched_rule = matched_rule


#: The verdict `evidence_verdict` returns when the doc-only exemption passes the
#: branch diff. Compare with `is`: a pass that review dispatches earned is another
#: object.
DOC_ONLY_EXEMPT = GateVerdict(True)


def _branch_diff(base_ref: str, cwd: str | None) -> BranchDiff | None:
    """Return the `BranchDiff` for `git diff <base>...HEAD`, or `None` when
    git could not be asked at all — "couldn't determine", not "nothing
    changed"."""

    try:
        return read_branch_diff(git_diff_runner(cwd or None, [f"{base_ref}...HEAD"]))
    except Exception:  # noqa: BLE001 - "couldn't determine", not "nothing changed"
        return None


def _dispatch_failure_verdict(evidence) -> GateVerdict | None:
    """The mechanical dispatch-failure veto. Takes priority over every
    exemption AND the terminal distinct-dispatch count."""
    if evidence.dispatch_failure_agents is None:
        return GateVerdict(
            False, _REGISTRY_READ_FAILURE_MESSAGE, "registry-read-failure"
        )
    if evidence.dispatch_failure_agents:
        return GateVerdict(
            False,
            _dispatch_failure_message(evidence.dispatch_failure_agents),
            "dispatch-failure-veto",
        )
    return None


def _doc_only_exemption_verdict(evidence, files: list[str]) -> GateVerdict | None:
    if evidence.doc_only_exempt and is_doc_only_changeset(files):
        return DOC_ONLY_EXEMPT
    return None


def _roster_coverage_verdict(evidence, cwd: str, diff) -> GateVerdict | None:
    """Block unless every lens the resolver computes for the branch diff
    has an in-window dispatch for this content. The roster is recomputed
    here, never taken from the orchestrator."""
    roster = roster_for(diff, cwd)
    if roster is None:
        return GateVerdict(
            False, _ROSTER_UNRESOLVABLE_MESSAGE, "lens-roster-unresolvable"
        )
    missing = missing_lenses(roster, evidence.agents_in_window)
    if missing:
        return GateVerdict(
            False, _missing_lenses_message(missing), "lens-roster-incomplete"
        )
    return None


def _dispatch_count_verdict(evidence, distinct_dispatch_count: int) -> GateVerdict:
    if distinct_dispatch_count >= _MIN_DISTINCT_DISPATCHES:
        return GateVerdict(True)
    if evidence.same_subject_dispatch_ever:
        return GateVerdict(False, _STALE_MESSAGE, "dispatch-evidence-stale")
    if evidence.any_dispatch_ever:
        return GateVerdict(
            False, _DIFFERENT_CONTENT_MESSAGE, "dispatch-evidence-different-content"
        )
    return GateVerdict(False, _NO_DISPATCH_MESSAGE, "dispatch-evidence-missing")


def evidence_verdict(
    current_hash: str,
    cwd: str,
    diff,
) -> GateVerdict:
    """Whether the dispatch ledger proves a complete, recent review of
    `current_hash`: `_dispatch_failure_verdict` first, then
    `_doc_only_exemption_verdict`, `_dispatch_count_verdict`, and finally
    `_roster_coverage_verdict` — every lens the resolver computes for the
    branch diff must have been dispatched. An unexpected error rejects."""
    try:
        before_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        evidence = evaluate_dispatch_ledger(
            cwd, before_ts, WINDOW_SECONDS, current_hash
        )
        if evidence.read_failure_reason is not None:
            return GateVerdict(
                False, _READ_FAILURE_MESSAGE, "dispatch-ledger-read-failure"
            )

        verdict = _dispatch_failure_verdict(evidence)
        if verdict is not None:
            return verdict

        verdict = _doc_only_exemption_verdict(evidence, diff.files)
        if verdict is not None:
            return verdict

        verdict = _dispatch_count_verdict(evidence, len(evidence.agents_in_window))
        if not verdict.passed:
            return verdict

        roster_verdict = _roster_coverage_verdict(evidence, cwd, diff)
        if roster_verdict is not None:
            return roster_verdict
        return GateVerdict(True)
    except Exception:  # noqa: BLE001 - fail CLOSED: an unexpected error is not a pass
        return GateVerdict(False, _READ_FAILURE_MESSAGE, "dispatch-ledger-read-failure")


class GateInputs(NamedTuple):
    """The branch as the gate sees it: its diff hash and its `BranchDiff`."""

    current_hash: str
    diff: BranchDiff


class PreparedGate(NamedTuple):
    """A `GateInputs` and the `.pr-review-passed` file path."""

    current_hash: str
    diff: BranchDiff
    gate_file: Path


#: Why the gate could not read its own state, by the check that failed. Each
#: value is the suffix of the `gate-setup-failure-<reason>` boundary rule and
#: the clause the block message names.
SETUP_FAILURE_DETAIL = {
    "base-ref": "the branch's base ref could not be resolved",
    "diff-hash": "the branch diff could not be hashed, or is empty",
    "file-list": "the branch diff's file list could not be read",
    "gate-path": "the .claude/memory/.pr-review-passed path could not be resolved",
}


def _probe_inputs(cwd: str) -> tuple[GateInputs | None, str | None]:
    """The branch's diff hash and `BranchDiff`; on failure, the key of
    `SETUP_FAILURE_DETAIL` naming the first check that failed. Read-only.
    Fails closed: a failure, including an unexpected exception, is never a
    pass.

    Two failure modes beyond a git error:

    - `default_base_ref()` returning `None` (the base ref could not be
      resolved at all — a routine state in a shallow/single-branch clone) is
      a hard setup failure, not a reason to fall back to `"HEAD"` and
      evaluate `git diff HEAD...HEAD`, which would succeed with an
      empty-input digest and silently pass the gate.
    - `current_hash == EMPTY_DIGEST` — whether from the `None`-base-ref
      case above, a genuinely empty branch diff, or any other git failure
      `branch_diff_gate_hash()` fails closed to — is refused outright rather
      than handed back as an ordinary hash to compare: the empty digest is a
      CONSTANT, and treating it as comparable evidence would let one dispatch
      recorded while nothing was staged corroborate any later PR whose gate
      hash also happens to be empty.
    """
    reason = "base-ref"
    try:
        base_ref = review_gate_hash.default_base_ref(cwd)
        if base_ref is None:
            return None, reason
        reason = "diff-hash"
        current_hash = review_gate_hash.branch_diff_gate_hash(base_ref, cwd)
        if current_hash == review_gate_hash.EMPTY_DIGEST:
            return None, reason
    except Exception:  # noqa: BLE001 - fail CLOSED: setup failure is not a pass
        return None, reason
    diff = _branch_diff(base_ref, cwd)
    if diff is None:
        return None, "file-list"
    return GateInputs(current_hash, diff), None


def probe_gate(cwd: str) -> tuple[PreparedGate | None, str | None]:
    """`_probe_inputs` plus the gate-file path, as a `PreparedGate`; on
    failure `None` and the key of `SETUP_FAILURE_DETAIL` for the check that
    failed. One probe serves both, so a failure is never probed twice."""
    state, reason = _probe_inputs(cwd)
    if state is None:
        return None, reason
    try:
        gate_file = artifact_paths.resolve_file(
            "memory", artifact_paths.PR_REVIEW_GATE_FILE_NAME, cwd
        )
    except Exception:  # noqa: BLE001
        return None, "gate-path"
    return PreparedGate(state.current_hash, state.diff, gate_file), None


def read_gate_inputs(cwd: str) -> GateInputs | None:
    """The branch's current branch-diff hash and `BranchDiff`, without touching
    the file system; `None` on failure."""
    return _probe_inputs(cwd)[0]


def prepare_gate(cwd: str) -> PreparedGate | None:
    """`read_gate_inputs(cwd)` plus the path of the `.pr-review-passed` gate
    file; `None` on failure. Resolving the path can move a gate file from the
    legacy `memory/` directory. Whoever writes the file creates its directory."""
    return probe_gate(cwd)[0]
