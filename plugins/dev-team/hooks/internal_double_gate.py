#!/usr/bin/env python3
"""internal_double_gate — Claude Code PreToolUse:Bash hook (#2128).

Wires `skills/test-design/scripts/internal_double_detector.py` (#2127) into
a blocking position: an unwaived `high`-severity internal-collaborator
double, found among the files changed in the current branch's diff, blocks
`gh pr create` until it's fixed or waived.

Same trigger point as `hooks/pre_pr_review.py`
(`gh_pr_create_detect.is_gh_pr_create_command`) — issue #2128's own body
cites `hooks/pre_commit_review.py` as precedent, but that file is a
documented no-op superseded by `pre_pr_review.py` per #1886 (the review
gate moved from `git commit` to `gh pr create` time). This hook follows
`pre_pr_review.py`'s actual current architecture instead.

**Scoped for precision, not completeness — by design, not by accident.**
Only `high` findings among files changed in the branch diff are grounds to
block (`internal_double_detector.changed_files_since`/`analyze_since`
filter the findings, not the scan — `analyze()` itself still walks the
whole tree every run, so this scoping buys precision, not latency: don't
describe it as a speed optimization). This hook is NOT the correctness
backstop: the required `"Plugin content & hooks"` CI check
(`plugins/dev-team/tests/skills/test_internal_double_detector.py::
test_full_repo_scan_has_no_high_severity_findings`) re-resolves the full
first-party index and re-scans every test file, unfiltered, on every PR —
including the one case this hook cannot see (a `high` finding whose target
collaborator only just became resolvable because of a *new production
file* in this same diff, while the double's own test file is untouched).
That disclosed gap is why both enforcement points exist; this hook's block
message says so rather than implying it is the only guarantee.

On any setup failure — base-ref resolution fails, the branch-diff git call
itself fails independently of that, or the detector module cannot be
imported at all — this hook ALWAYS fails open to no-block (an ADVISORY
line as hook JSON with exit 0, shown to the model and the developer). It never falls
back to evaluating the unfiltered/unscoped findings as grounds to block:
that would block on files the current PR
never touched, inverting the whole point of scoping. (Contrast this with
`internal_double_detector.py`'s own `--changed-since --strict` CLI flag,
which deliberately makes the OPPOSITE choice on a git failure — falling
back to the unscoped result for a human running the CLI interactively, who
can read the ADVISORY and judge for themselves. That CLI-only exception is
tested in `test_internal_double_detector.py` and never applies here.)

Bypass: `INTERNAL_DOUBLE_GATE_BYPASS_REASON` (non-empty) allows the PR and
is audit-logged to the SAME `.claude/metrics/gate-bypass-audit.jsonl`
stream `pre_pr_review.py` writes to (distinguished by `triggeredBy`) —
established shared-stream convention, not a new audit file per gate.

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin
    Exit 0: allow the tool call (silent-pass, or an ADVISORY line in hook JSON
            for the model and the developer)
    Exit 2: block the tool call (feedback returned to Claude on stderr,
            repeated on stdout)

Stdlib-only.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

_HOOK_DIR = Path(__file__).resolve().parent
_PLUGIN_DIR = _HOOK_DIR.parent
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


try:
    from stdin_json import read_stdin_json  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - fallback keeps the hook self-contained
    # Still enforces, so the import itself is not recorded. This stand-in drops
    # a payload it cannot read, as the real helper does.
    def read_stdin_json(gate: bool = False) -> dict | None:  # type: ignore[misc]
        try:
            return json.loads(sys.stdin.read() or "{}")
        except (ValueError, OSError):
            queue_fail_open("payload-unreadable")
            return None


try:
    from gh_pr_create_detect import (  # type: ignore[import-not-found]
        is_gh_pr_create_command,
    )
    from hook_output import (  # type: ignore[import-not-found]
        BLOCK_EXIT_CODE,
        advise,
        block,
        emit_advice,
    )
except ImportError:  # pragma: no cover - degraded fallback: never trigger
    BLOCK_EXIT_CODE = 2

    def is_gh_pr_create_command(command: str) -> bool:  # type: ignore[misc]
        # Never triggers, so a PR creation passes ungated. Record that case
        # only: any other command was never going to be gated.
        if re.search(r"\bgh\s+pr\s+create\b", command):
            queue_fail_open("import-fallback")
        return False


try:
    from review_gate_hash import default_base_ref  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - degraded fallback: always advisory
    # `_evaluate` records the unresolved base ref as a failed probe.
    def default_base_ref(_cwd=None):  # type: ignore[misc]
        return None


try:
    from boundary_events import (  # type: ignore[import-not-found]
        emit_boundary_event as _emit_boundary_event,
    )
except ImportError:  # pragma: no cover

    def _emit_boundary_event(*_args, **_kwargs) -> None:  # type: ignore[misc]
        return None


def emit_boundary_event(*args, **kwargs) -> None:
    """Local safety net (#859): even a misbehaving helper must never affect
    this hook's exit code, stdout, or stderr."""
    try:
        _emit_boundary_event(*args, **kwargs)
    except Exception:  # noqa: BLE001, S110 - fail-open by design
        pass


try:
    from atomic_state import (  # type: ignore[import-not-found]
        append_line_locked,
    )
except ImportError:  # pragma: no cover

    def append_line_locked(  # type: ignore[misc]
        path: Path, line: str, *, delay_env_var=None, fail_open: bool = True
    ) -> None:
        if not fail_open:
            raise OSError("atomic_state unavailable (degraded import)")


try:
    from artifact_paths import (
        resolve_file as _resolve_file,  # type: ignore[import-not-found]
    )
except ImportError:  # pragma: no cover

    def _resolve_file(category, filename, root=None):  # type: ignore[misc]
        return Path(root or ".") / ".claude" / category / filename


# The detector lives with the test-design skill, not hooks/lib — this hook
# reuses it rather than keeping a second, drifting copy of the extraction
# logic (same reuse convention `stryker_xunit_shim_guard.py` follows for
# `xunit_v3_feature_detector`, from `skills/mutation-testing/scripts`).
_DETECTOR_DIR = _PLUGIN_DIR / "skills" / "test-design" / "scripts"
if str(_DETECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_DIR))

# The reason the detector stand-in returns. The stand-in already recorded that
# failure, so `_evaluate` does not record it again as a probe.
_DETECTOR_UNAVAILABLE = "internal_double_detector unavailable"

try:
    from internal_double_detector import (  # type: ignore[import-not-found]
        _RECALL_BOUNDS_STATEMENT,
        analyze_since,
    )
except ImportError:  # pragma: no cover - degraded fallback, skill tree unreachable

    def analyze_since(_root, _ref):  # type: ignore[misc]
        # Reached only for a PR creation with a resolved base ref: the gate
        # would have run and cannot.
        queue_fail_open("import-fallback")
        return [], _DETECTOR_UNAVAILABLE

    _RECALL_BOUNDS_STATEMENT = ""  # type: ignore[misc]


def _record_bypass_audit(reason: str, cwd: str) -> None:
    """Append one accountability line to the SAME
    `.claude/metrics/gate-bypass-audit.jsonl` stream `pre_pr_review.py`
    writes to, distinguished by `triggeredBy`. Fail-open: any failure to
    resolve the path, create the directory, or write the line logs a
    diagnostic to stderr and never blocks the PR."""
    entry = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hook": "internal_double_gate",
        "triggeredBy": "INTERNAL_DOUBLE_GATE_BYPASS_REASON",
        "reason": reason,
        "cwd": cwd,
    }
    try:
        audit_log_path = _resolve_file("metrics", "gate-bypass-audit.jsonl", cwd)
        audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        append_line_locked(
            audit_log_path,
            json.dumps(entry, separators=(",", ":")) + "\n",
            fail_open=False,
        )
    except OSError as exc:
        sys.stderr.write(
            f"[internal_double_gate] failed to record bypass audit: {exc}\n"
        )


def _block_message(high_findings: list[dict]) -> str:
    lines = "\n".join(f["message"] for f in high_findings)
    return (
        "[BLOCK] internal-double-gate: unwaived internal-collaborator "
        "double(s) in this diff\n\n"
        f"{lines}\n\n"
        f"{_RECALL_BOUNDS_STATEMENT}\n\n"
        "This hook only flags findings among files changed in this diff; "
        'the required "Plugin content & hooks" CI check re-scans the '
        "whole repo unfiltered on every PR and is the actual completeness "
        "guarantee, not this hook. Fix the double, or add an inline "
        "`double-waiver: B<n> — <reason>` comment naming one of the three "
        "blockers — see knowledge/internal-collaborator-doubling.md.\n\n"
        "To bypass this gate for a legitimate exception, set "
        "INTERNAL_DOUBLE_GATE_BYPASS_REASON in the environment "
        "(audit-logged)."
    )


def _evaluate(cwd: str, base_ref: str | None) -> tuple[int, str]:
    """Core evaluation, callable directly (no stdin/exit) so it's testable
    without going through `main()`. Returns (exit_code, message) — message
    may be empty (true silent-pass), an ADVISORY line (exit 0, delivered),
    or a [BLOCK] body (exit 2, written to stderr and stdout by the caller)."""
    if base_ref is None:
        queue_fail_open("probe-failed")
        message = (
            "ADVISORY: internal-double-gate: could not resolve the "
            "branch's base ref — gate not enforced this run"
        )
        return 0, message

    try:
        findings, reason = analyze_since(Path(cwd), base_ref)
    except Exception as exc:  # noqa: BLE001 - fail-open: a detector bug must
        # always surface as ADVISORY, never as silence AND never as a block.
        # Without this boundary, any exception other than the three named
        # setup failures above would propagate to the entry point's
        # fail-open guard (`on_error=0`) — still non-blocking, but with NO
        # stdout at all, leaving no signal that the gate didn't run.
        queue_fail_open("probe-failed")
        message = (
            f"ADVISORY: internal-double-gate: detector raised {exc!r} — "
            "gate not enforced this run"
        )
        return 0, message
    if reason is not None:
        if reason != _DETECTOR_UNAVAILABLE:
            queue_fail_open("probe-failed")
        message = (
            f"ADVISORY: internal-double-gate: {reason} — gate not "
            "enforced this run (never falls back to blocking on the "
            "unscoped/unfiltered result)"
        )
        return 0, message

    high = [f for f in findings if f["verdict"] == "high"]
    if not high:
        return 0, ""

    return BLOCK_EXIT_CODE, _block_message(high)


def _evaluate_branch(cwd: str) -> tuple[int, str]:
    """Resolve the base ref and evaluate the diff. A raise on the way becomes
    the same advisory as any other setup failure, so the gate never goes
    silent."""
    try:
        return _evaluate(cwd, default_base_ref(cwd))
    except Exception as exc:  # noqa: BLE001 - fail-open: advise, never block
        queue_fail_open("probe-failed")
        return 0, (
            f"ADVISORY: internal-double-gate: could not evaluate the diff: {exc!r} "
            "\u2014 gate not enforced this run"
        )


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

    reason = os.environ.get("INTERNAL_DOUBLE_GATE_BYPASS_REASON", "").strip()
    if reason:
        _record_bypass_audit(reason, cwd)
        emit_boundary_event(
            cwd,
            "internal_double_gate",
            "Bash",
            "bypass",
            "INTERNAL_DOUBLE_GATE_BYPASS_REASON",
            session_id,
        )
        return 0

    exit_code, message = _evaluate_branch(cwd)

    if exit_code == BLOCK_EXIT_CODE:
        block(message, user_remedy=True)
        emit_boundary_event(
            cwd,
            "internal_double_gate",
            "Bash",
            "block",
            "unwaived-high-finding",
            session_id,
        )
    elif message:
        advise("PreToolUse", [message], notify_user=True)
        emit_advice()

    return exit_code


if __name__ == "__main__":
    sys.exit(guarded(main, "internal_double_gate", on_error=0))
