#!/usr/bin/env python3
"""pre_pr_review — Claude Code PreToolUse:Bash hook (#1886).

Successor to `hooks/pre_commit_review.py`'s review-corroboration gate.
Design decision (issue #1886, resolved): the gate moves from `git commit` to
`gh pr create` — a branch is now free to accumulate any number of local
commits without paying the review-panel cost at each one; the hard block
fires once, against the branch's FULL diff vs. its base, at PR-creation
time.

WHY A NEW MODULE RATHER THAN REPURPOSING `pre_commit_review.py` IN PLACE
(documenting the choice the issue explicitly left open): `pre_commit_review.py`
grew, across #1461/#1476/#1627/#1763/#1801 and further re-reviews, an enormous
amount of machinery specific to `git commit`'s command shape — per-target
`-C`/`--git-dir`/`--work-tree` resolution, `-a`/pathspec-form-commit detection,
cosmetic-delta carry-forward across re-stages, and a `--no-verify`/`-n`
flag-based bypass. None of that transfers to `gh pr create`, which has no `-C`
equivalent, no pathspec-commit-shaped ambiguity, and no native
`--no-verify`-shaped flag to key a bypass off. Reusing that file's own
git-commit-specific detector/hash pair in place would have meant either
carrying dead complexity forward or performing a much larger, riskier
in-place rewrite than standing up a new, deliberately leaner module that
reuses the SHARED library pieces (`review_gate_hash.py`,
`review_gate_corroboration.py`, `boundary_events.py`, `atomic_state.py`,
`artifact_paths.py`) both hooks depend on. `pre_commit_review.py` itself is
now a documented no-op (see its own module docstring) rather than deleted,
since deleting it would strand the many docs/tests/skills that still name it
in prose describing this exact migration.

WHAT CHANGED, MECHANICALLY, FROM THE COMMIT-TIME GATE:

- **Trigger**: `gh pr create` (`hooks/lib/gh_pr_create_detect.py`) instead of
  `git commit`. Any other Bash command passes through immediately (exit 0).
- **Hash**: `hooks/lib/review_gate_hash.py`'s `branch_diff_gate_hash(base_ref,
  cwd)` — `git diff <base>...HEAD`, the WHOLE branch diff against its
  merge-base with the resolved default branch (`default_base_ref()`) —
  instead of `git diff --cached` (one commit's staged patch).
- **Recency window anchor**: `before_ts` is the CURRENT time at
  `gh pr create` invocation, not a gate file's own mtime (design decision,
  #1886: "anchor to before PR creation"). A multi-commit branch may have been
  reviewed well before its final commit; anchoring on "now" rather than on
  when some earlier `/dev-team:code-review` run happened to write the gate file means
  the window's only real question is "did genuine, distinct review-agent
  dispatches occur recently, for THIS exact branch-diff content" — not "did
  they happen shortly before an arbitrary earlier file write".
- **Gate file**: `.claude/memory/.pr-review-passed` (new; distinct from
  `.claude/memory/.review-passed`, whose only remaining writer/reader is now
  historical prose — see `pre_commit_review.py`'s docstring).
- **Bypass**: `PR_GATE_BYPASS_REASON` (an env var, not a `--no-verify`/`-n`
  command-line flag — `gh pr create` has no such native flag to key off).
  Mirrors #709's pattern for the ORIGINAL commit-time gate: when set to a
  non-empty value, the PR is allowed and the bypass is durably logged to
  `.claude/metrics/gate-bypass-audit.jsonl` (the SAME stream, distinguished
  by `triggeredBy: "PR_GATE_BYPASS_REASON"`); when unset, the ordinary gate
  evaluation applies — there is no separate "you tried to bypass but forgot
  the reason" message, because there is no separate flag to detect trying
  without one.

EVIDENCE CHECK: the ledger half of the decision lives in
`hooks/lib/pr_review_evidence.py`, shared with the gate writer. If that module
cannot import, this hook fails closed: every `gh pr create` is blocked, and the
lane's `integrate` reports the review-gate check as degraded (`DEGRADED`).

CORROBORATION: reused from `hooks/lib/review_gate_corroboration.py` — >= 1
distinct, registered review-agent dispatch (or a sanctioned doc-only
exemption) recorded in the recency window, live-registry re-validated, with
the #1763 dispatch-failure veto taking priority over every exemption.

ROSTER COVERAGE: a dispatch count cannot tell a full panel from a partial
one, and the orchestrator picks which lenses it dispatches. The gate
therefore recomputes the lens roster for the branch diff with the same
computation `/code-review` step 3 dispatches from
(`skills/code-review/scripts/required_roster.py`, through
`hooks/lib/review_roster_coverage.py`) and
blocks unless every roster lens has an in-window dispatch for this content.
A roster it cannot compute blocks. A single-agent `--agent <name>` review
is a partial panel, so its exemption event no longer opens the gate.

DELIBERATELY DROPPED, not carried forward from `pre_commit_review.py`
(explicit scope decisions, not oversights):

1. **Cosmetic-delta carry-forward** (#1627): existed to stop a whitespace-only
   re-stage from forcing a fresh review-agent dispatch before the NEXT commit.
   That friction was a direct consequence of gating every commit; since this
   gate fires once, at PR-creation time, against the branch's cumulative
   diff, the scenario it existed to relieve no longer arises here.
2. **Multi-target `-C`/`--git-dir`/`--work-tree` resolution** (#1801): a
   `git commit` can retarget which repository it commits to; `gh pr create`
   has no equivalent multi-repository ambiguity — it always targets the
   current repository's configured remote.
3. **`-a`/pathspec-form-commit detection** (#1476): specific to `git commit`
   committing tracked-file changes that were never `git add`-ed; has no
   `gh pr create` analogue (a PR is always opened against whatever is
   already committed to the branch).

CLOSED (#1886 follow-up, extended by #1904 Bug 2b): `/code-review` step 9
calls `skills/code-review/scripts/write_pr_review_gate.py`, which applies
the same evidence checks (`hooks/lib/pr_review_evidence.py`) and only then writes
`.claude/memory/.pr-review-passed` with a hash bound to the branch diff (`branch_diff_gate_hash(default_base_ref(cwd), cwd)`, via this
module's own `review_gate_hash.py --branch-diff` CLI mode), for an
auto-scoped uncommitted-changes review OR a `--since <base>`-scoped one
that passed — the latter is the shape `/pr`'s own `/dev-team:code-review --since
"$BASE" --json` call actually takes, the only real path to `gh pr create`.
`review_gate_hash.py`'s sibling `review_gate_hash()` (the staged-diff hash)
is no longer written to any gate file at all — `.review-passed` is retired.
`hooks/agent_dispatch_ledger.py` now stamps a dispatch's `subject_hash` with
this same branch-diff hash whenever nothing is staged (the routine state
during a `--since <base>`-scoped review, since `/pr`'s step 1 requires a
clean working tree first) — closing the mismatch for that shape completely,
since every dispatch during it and step 9's own write agree on one content
domain.

KNOWN RESIDUAL GAP, disclosed rather than silently accepted (narrower than
before #1904, still out of this fix's own scope): for an **auto-scoped
uncommitted-changes** review, `agent_dispatch_ledger.py` still stamps the
staged-diff hash (something IS staged in that mode), which is mathematically
identical to step 9's branch-diff write only in the common
single-commit-then-PR shape (a branch cut from its base, reviewed once while
staged, committed, then a PR opened immediately). On a branch with multiple
separate review-and-commit cycles in THAT mode, the branch-diff hash written
at step 9 won't match an earlier cycle's dispatch `subject_hash`, and this
gate correctly falls through to the "no dispatch found" block on a real
`gh pr create`, requiring a fresh `/dev-team:code-review` run — a `--since <base>`
re-review now closes cleanly per the paragraph above, or the audited
`PR_GATE_BYPASS_REASON` escape hatch remains available — before it opens.

`gh_pr_create_detect.is_gh_pr_create_command`'s own docstring discloses its
detection gap (no `<shell> -c` unwrapping, no command-substitution
unwrapping, ...) — a much lighter heuristic than
`pre_commit_detect.is_git_commit_command`'s five-round-hardened one; see
that module's own docstring for why that difference is a deliberate,
disclosed scope decision, not an oversight.

Contract (docs/python-hook-contract.md):
    Input : JSON on stdin (Claude Code PreToolUse:Bash payload)
    Exit 0: allow the tool call
    Exit 2: block the tool call (feedback returned to Claude on stderr,
            repeated on stdout)

Stdlib-only.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_HOOK_DIR = Path(__file__).resolve().parent
_LIB_DIR = _HOOK_DIR / "lib"

sys.path.insert(0, str(_LIB_DIR))

try:
    from hook_runner import guarded, queue_fail_open
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it

    def queue_fail_open(rule_id):
        return None

    def guarded(main, hook, on_error=None):
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error


# Set by either import fallback below; read once, after both.
_degraded = False

try:
    from artifact_paths import (
        resolve_file as _resolve_file,  # type: ignore[import-not-found]
    )
    from atomic_state import (  # type: ignore[import-not-found]
        append_line_locked as _append_line_locked,
    )
    from boundary_events import (  # type: ignore[import-not-found]
        emit_boundary_event as _emit_boundary_event,
    )
    from gh_pr_create_detect import (  # type: ignore[import-not-found]
        is_gh_pr_create_command,
    )
    from hook_output import block  # type: ignore[import-not-found]
    from stdin_json import read_stdin_json  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - degraded-import fallback
    _degraded = True

    # `block` has no stand-in: with no payload, `main()` returns before it.
    def read_stdin_json(gate: bool = False) -> dict | None:  # type: ignore[misc]
        # With no payload the gate allows every command, so it is off for this
        # run. Record it here, where the stand-in takes effect.
        queue_fail_open("import-fallback")
        return None

    def is_gh_pr_create_command(_command: str) -> bool:  # type: ignore[misc]
        return False

    def _resolve_file(  # type: ignore[misc]
        category: str, filename: str, root=None, migrate: bool = True
    ) -> Path:
        repo_root = Path(__file__).resolve().parents[3]
        return repo_root / ".claude" / category / filename

    def _emit_boundary_event(*_args, **_kwargs) -> None:  # type: ignore[misc]
        return None

    def _append_line_locked(  # type: ignore[misc]
        path: Path, line: str, *, delay_env_var=None, fail_open: bool = True
    ) -> None:
        # Degraded-import fallback: atomic_state itself couldn't be
        # imported, so no hardened append is available. Unlike the OLD
        # pre_commit_review.py fallback this replaces, this does NOT fall
        # back to a plain unlocked `open(path, "a")` (#1904 item 5's own
        # disclosed gap for that pattern) — a failed audit write is already
        # fail-open by design (a bypass proceeds either way), so degrading
        # further to "don't write at all" costs nothing beyond the audit
        # trail entry itself, and avoids reintroducing the O_NOFOLLOW gap
        # the shared helper exists to close.
        if not fail_open:
            raise OSError("atomic_state unavailable (degraded import)")


# Two constants, imported on their own with literal fallbacks: a module that
# lacks one of them (a partial upgrade) must not switch the whole hook off
# through the block above. `_GATE_FILE_NAME` is not used here: the lane reads
# it to remove the same gate file this hook checks.
try:
    from artifact_paths import (  # type: ignore[import-not-found]
        PR_REVIEW_GATE_FILE_NAME as _GATE_FILE_NAME,
    )
except Exception:  # noqa: BLE001 - fall back to the literal name
    _GATE_FILE_NAME = ".pr-review-passed"
try:
    from review_gate_hash import (  # type: ignore[import-not-found]
        EMPTY_DIGEST as _EMPTY_DIGEST,
    )
except Exception:  # noqa: BLE001 - the digest `sha256(b"")`
    _EMPTY_DIGEST = hashlib.sha256(b"").hexdigest()

# The evidence check has its own import, apart from the block above: when only
# it fails, `main()` still runs and the gate fails closed. Falling back with
# the block above would instead turn the whole hook off. Any exception counts,
# not only `ImportError`: one escaping here exits 1, which Claude Code treats
# as non-blocking, so `gh pr create` would be allowed.
try:
    from pr_review_evidence import (  # type: ignore[import-not-found]
        SETUP_FAILURE_DETAIL,
        GateVerdict,
        evidence_verdict,
        prepare_gate,
        probe_gate,
    )
except Exception:  # noqa: BLE001 - fail closed: any import failure blocks every PR
    # Fail closed: with no evidence check, no PR is allowed. `prepare_gate`
    # returning `None` is the gate-setup failure, which `main()` blocks after
    # the bypass check; `DEGRADED` makes the lane report degraded mode.
    _degraded = True

    class GateVerdict:  # type: ignore[no-redef]
        __slots__ = ("matched_rule", "message", "passed")

        def __init__(self, passed: bool, message: str = "", matched_rule: str = ""):
            self.passed = passed
            self.message = message
            self.matched_rule = matched_rule

    SETUP_FAILURE_DETAIL = {  # type: ignore[no-redef]
        "evidence-check": "the review-evidence check could not be loaded",
    }

    def prepare_gate(cwd: str):  # type: ignore[misc]
        return None

    def probe_gate(cwd: str):  # type: ignore[misc]
        return None, "evidence-check"

    def evidence_verdict(current_hash: str, cwd: str, diff):  # type: ignore[misc]
        return GateVerdict(
            False,
            "BLOCKED: The review-evidence check could not be loaded — this is "
            "an infra problem, not evidence that no review happened.\n",
            "dispatch-ledger-read-failure",
        )


# The dependency-only exemption has its own import for the same reason as the
# evidence check: when it cannot load, every dependency-only branch keeps the
# full gate (fail closed), and the rest of the hook still runs.
try:
    from dependency_file_classifier import (  # type: ignore[import-not-found]
        is_dependency_only_changeset,
    )
except Exception:  # noqa: BLE001 - fail closed: no exemption
    _degraded = True

    def is_dependency_only_changeset(files):  # type: ignore[misc]
        return False


#: True when an import fallback above stands in for part of the hook, so its
#: decision is not the real gate's. The lane's `integrate` reads it before
#: it trusts the hook.
DEGRADED = _degraded


def emit_boundary_event(*args, **kwargs) -> None:
    """Local safety net (#859): even a misbehaving helper must never affect
    this hook's exit code, stdout, or stderr."""
    # fail-open by design
    with contextlib.suppress(Exception):
        _emit_boundary_event(*args, **kwargs)


# The env var must be set in a process environment this hook's own process
# actually inherits — e.g. `export PR_GATE_BYPASS_REASON=<reason>` in your
# shell profile, or a session-level persistent env config. An inline
# `PR_GATE_BYPASS_REASON=<reason> gh pr create ...` prefix on the SAME
# command line does NOT work (#2147): that assignment is scoped to the
# subshell that runs `gh`, which this PreToolUse hook — a separate process
# that runs BEFORE that subshell exists — never sees. Confirmed directly
# against this hook's own architecture (a PreToolUse hook reads
# `tool_input.command` as text; it does not execute it, and inline shell
# assignments are never reflected into a sibling process's `os.environ`).
_BYPASS_HINT = (
    "To bypass: set PR_GATE_BYPASS_REASON as a real, inherited environment "
    "variable before this command runs (e.g. `export "
    "PR_GATE_BYPASS_REASON=<reason>`) — NOT as an inline "
    "`PR_GATE_BYPASS_REASON=<reason> gh pr create ...` prefix on the same "
    "line, which this hook cannot see and will not honor.\n"
)

_BLOCK_MESSAGE = (
    "BLOCKED: Code review required before opening a PR.\n"
    "\n"
    "Run /dev-team:code-review scoped to this branch's diff vs. its base, then\n"
    "retry `gh pr create` — the PR will be allowed once review passes.\n"
)

_GATE_SETUP_FAILURE_MESSAGE = (
    "BLOCKED: Could not determine the review-gate's own state (the branch "
    "diff or the .claude/memory/.pr-review-passed path) — check that "
    ".claude/memory is a writable directory and the git repository is "
    "healthy; this is an infra problem, not evidence that no review "
    "happened.\n"
)


def _setup_failure_message(reason: str) -> str:
    """`_GATE_SETUP_FAILURE_MESSAGE` plus the check that failed."""
    detail = SETUP_FAILURE_DETAIL.get(reason, reason)
    return f"{_GATE_SETUP_FAILURE_MESSAGE}Failed check ({reason}): {detail}.\n"


def _block_with_bypass_hint(message: str) -> int:
    """Block with `message`, then the bypass hint, which every block of this
    hook ends with: the hint is a remedy for the user."""
    return block(f"{message}\n{_BYPASS_HINT}", user_remedy=True)


def _current_branch(cwd: str | None = None) -> str:
    try:
        completed = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=cwd or None,
            capture_output=True,
            check=False,
            text=True,
        )
    except (FileNotFoundError, OSError):
        return ""
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()


def _plugin_version() -> str:
    manifest = _HOOK_DIR / ".." / ".claude-plugin" / "plugin.json"
    try:
        data = json.loads(manifest.read_text())
        version = data.get("version")
        if isinstance(version, str) and version:
            return version
    except (OSError, ValueError):
        pass
    return "unknown"


def _record_bypass_audit(reason: str, file_count: int, cwd: str) -> None:
    """Append one accountability line to
    <project-root>/.claude/metrics/gate-bypass-audit.jsonl — the SAME
    stream `pre_commit_review.py`'s `--no-verify` bypass used, distinguished
    by `triggeredBy`. Fail-open: any failure to resolve the path, create the
    directory, or write the line logs a diagnostic to stderr and never
    blocks the PR."""
    entry = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "branch": _current_branch(cwd),
        "triggeredBy": "PR_GATE_BYPASS_REASON",
        "reason": reason,
        "stagedFileCount": file_count,
        "pluginVersion": _plugin_version(),
    }
    try:
        audit_log_path = _resolve_file("metrics", "gate-bypass-audit.jsonl", cwd)
        audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        _append_line_locked(
            audit_log_path,
            json.dumps(entry, separators=(",", ":")) + "\n",
            fail_open=False,
        )
    except OSError as exc:
        sys.stderr.write(f"[pre_pr_review] failed to record bypass audit: {exc}\n")


def _stored_gate_hash(gate_file: Path) -> str:
    """Read `.pr-review-passed`'s single line: the raw branch-diff hash.

    Fails CLOSED on ANY read/decode error (mirrors `pre_commit_review.py`'s
    own `_stored_gate_hashes()` — an unreadable gate file is not a pass).
    """
    try:
        lines = gate_file.read_text(errors="replace").strip().splitlines()
    except Exception:  # noqa: BLE001 - fail CLOSED
        return ""
    return lines[0].strip() if lines else ""


def _hash_verdict(gate_file: Path, current_hash: str) -> GateVerdict | None:
    """Lens: the hash-match check, evaluated first — a mismatch (or a
    missing/unreadable gate file) always rejects with `_BLOCK_MESSAGE`,
    regardless of how much genuine dispatch evidence exists.

    `current_hash == _EMPTY_DIGEST` is rejected with `_GATE_SETUP_FAILURE_MESSAGE`
    rather than treated as an ordinary mismatch (issue #1904 Bug 1) — defense
    in depth alongside `prepare_gate()`'s own guard, which already refuses to
    hand out an empty-digest `current_hash` in the first place, so this branch
    is not expected to fire via `main()`'s normal call path; it exists so a
    future caller of this function directly can't reintroduce the constant-hash
    collapse by skipping `prepare_gate()`.

    Returns a rejecting `GateVerdict` when the hash doesn't match; `None`
    when it matches, meaning "continue to the dispatch-ledger corroboration
    lenses".
    """
    if current_hash == _EMPTY_DIGEST:
        return GateVerdict(
            False, _GATE_SETUP_FAILURE_MESSAGE, "gate-setup-failure-empty-digest"
        )
    if not gate_file.is_file():
        return GateVerdict(False, _BLOCK_MESSAGE, "pre-pr-review")
    stored = _stored_gate_hash(gate_file)
    if not stored or stored != current_hash:
        return GateVerdict(False, _BLOCK_MESSAGE, "pre-pr-review")
    return None


def _evaluate_gate(
    gate_file: Path,
    current_hash: str,
    cwd: str,
    diff,
) -> GateVerdict:
    """Decide whether `.pr-review-passed` corroborates a genuine, recent,
    multi-agent review of the branch's full diff vs. its base (#1886).

    `_hash_verdict` first (always decisive on mismatch), then — only once the
    hash matches — `pr_review_evidence.evidence_verdict`, the ledger half of
    the decision that `write_pr_review_gate.py` applies too.
    """
    verdict = _hash_verdict(gate_file, current_hash)
    if verdict is not None:
        return verdict
    return evidence_verdict(current_hash, cwd, diff)


def _handle_bypass(cwd: str, file_count: int, session_id) -> int | None:
    """`main()` lens: the `PR_GATE_BYPASS_REASON` bypass. Returns 0 when a
    non-empty reason is set (allowing and auditing the bypass); `None`
    otherwise (not applicable — `main()` continues to the normal gate
    evaluation). There is no separate flag to detect "tried to bypass
    without a reason" (see module docstring) — an unset/empty env var simply
    means the ordinary gate applies."""
    reason = os.environ.get("PR_GATE_BYPASS_REASON", "").strip()
    if not reason:
        return None
    _record_bypass_audit(reason, file_count, cwd)
    emit_boundary_event(
        cwd, "pre_pr_review", "Bash", "bypass", "PR_GATE_BYPASS_REASON", session_id
    )
    return 0


def main() -> int:
    payload = read_stdin_json(gate=True)
    if payload is None:
        return 0

    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return 0
    command = str(tool_input.get("command") or "")

    if not is_gh_pr_create_command(command):
        return 0

    cwd = payload.get("cwd") or "."
    session_id = payload.get("session_id")

    prepared, setup_failure = probe_gate(cwd)

    # Bug 2a (#1904): check the bypass BEFORE a gate-setup failure returns —
    # `_GATE_SETUP_FAILURE_MESSAGE` itself documents `PR_GATE_BYPASS_REASON`
    # as the way out, but that was previously unreachable on this path since
    # `prepare_gate()`'s failure short-circuited before `_handle_bypass()`
    # ever ran. `-1` (module docstring: "branch diff unavailable") is the
    # sentinel file count for the audit record when setup itself failed —
    # there is no real file list to report a count for.
    file_count = len(prepared.diff.files) if prepared is not None else -1
    bypass_exit_code = _handle_bypass(cwd, file_count, session_id)
    if bypass_exit_code is not None:
        return bypass_exit_code

    if prepared is None:
        reason = setup_failure or "diff-hash"
        exit_code = _block_with_bypass_hint(_setup_failure_message(reason))
        emit_boundary_event(
            cwd,
            "pre_pr_review",
            "Bash",
            "block",
            f"gate-setup-failure-{reason}",
            session_id,
        )
        return exit_code
    current_hash, diff, gate_file = prepared

    if is_dependency_only_changeset(diff.files):
        emit_boundary_event(
            cwd, "pre_pr_review", "Bash", "record", "dependency-only-exempt", session_id
        )
        return 0

    verdict = _evaluate_gate(gate_file, current_hash, cwd, diff)
    if verdict.passed:
        with contextlib.suppress(OSError):
            gate_file.unlink()
        return 0

    exit_code = _block_with_bypass_hint(verdict.message)
    emit_boundary_event(
        cwd, "pre_pr_review", "Bash", "block", verdict.matched_rule, session_id
    )
    return exit_code


if __name__ == "__main__":
    sys.exit(guarded(main, "pre_pr_review", on_error=0))
