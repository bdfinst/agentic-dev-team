#!/usr/bin/env python3
"""pre_tool_guard.py — Claude Code PreToolUse hook (Python port of pre-tool-guard.sh).

Runs before Write, Edit and NotebookEdit tool calls. Blocks writes to sensitive paths
(credentials, secrets, keys). Warns on writes to protected config files.
Enforces freeze-mode's scope lock when a freeze-state file is active.

Input : JSON on stdin with `tool_input.file_path`, `tool_input.path` or
        `tool_input.notebook_path` (NotebookEdit), read in that order.
Output: exit 2 to block (message on stderr and stdout); exit 0 to allow,
with a protected-file warning as hook JSON on stdout.
Config: `hooks/guards.json` (same directory as the hook itself — shared
across sessions deliberately; sensitive-path patterns are global, not
per-repo).

Freeze state (issue #1890) is resolved per invoking repo, NOT relative to
this hook's own `script_dir`. In a real installed session `script_dir` is
the shared plugin cache (`~/.claude/plugins/cache/bfinster/dev-team/<ver>/
hooks/`) — one location shared by every concurrently-running session,
worktree, and project on the machine. Resolving freeze state there let one
session's `/freeze` scope-lock every other, unrelated session's Write/Edit
calls. `main()` instead resolves it via `hooks/lib/artifact_paths.py`'s
`resolve_file()`, keyed off the tool call's own `cwd` — landing at
`<repo-root>/.claude/hooks/freeze-state.json`, the same per-repo `.claude/`
convention `.review-passed` and other runtime state already use.

Two follow-up fixes (issue #1904 items 7, 11, 14):

- (#1904 item 11) `main()` no longer calls the `git rev-parse`-based
  `project_root()` unconditionally on every Write/Edit. `_cheap_freeze_inactive()`
  proves freeze is inactive with a plain filesystem stat when `cwd` is
  unambiguously the repo root itself (a `.git` entry exists directly under
  it); only when that check is inconclusive does `main()` fall through to
  the git-based resolution — mirroring the cheap-stat fast path #1861 added
  for the higher-frequency PostToolUse `*` matcher.
- (#1904 items 7, 14) `evaluate()`'s freeze-mode allowlist match now
  relativizes `tool_input.file_path` against the freeze-scoped repo root
  before matching — a real session reports an ABSOLUTE `file_path`, which
  can never match a repo-relative glob like `.claude/plans/*.md` (item 14).
  Doing so safely requires knowing whether `file_path` even resolves inside
  the SAME repo `cwd` resolved to: `evaluate()` treats a `file_path` that
  resolves to a different repo root entirely as outside freeze's scope —
  neither blocked nor exempted by that repo's allowlist — rather than
  matching a relativized path fragment against an unrelated repo (item 7).

A third follow-up (post-#1904 review): a candidate whose resolved form
lands outside `repo_root` even though its UNRESOLVED, cwd-joined form was
inside it is a symlink escape (e.g. a `tests/` directory symlinked
elsewhere) — `_freeze_verdict()` blocks that case rather than falling
through to the ordinary sensitive-path/warn checks, since a scope lock
crossing a symlink must never be silently permitted.
"""

from __future__ import annotations

import fnmatch
import json
import os
import sys
from pathlib import Path
from typing import NamedTuple

_LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(_LIB_DIR) not in sys.path:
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


import artifact_paths
from boundary_events import emit_boundary_event as _emit_boundary_event
from hook_output import BLOCK_EXIT_CODE, advise, block, emit_advice


def emit_boundary_event(*args, **kwargs) -> None:
    """Local safety net (#859): even a misbehaving helper must never affect
    this hook's exit code, stdout, or stderr."""
    try:
        _emit_boundary_event(*args, **kwargs)
    except Exception:  # noqa: BLE001, S110 - fail-open by design
        pass


_DEFAULT_BLOCKED = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.token",
    "*credential*",
    "*secret*",
]
# A word pattern has the shape `*word*` (`*secret*`, `*password*`). Blocked
# patterns match the whole repo-relative path, directories included, so
# `*` crosses `/`.
#
# The only exemptions:
#   - `.env.example` skips the `.env` family of patterns.
#   - A file with a source suffix whose repo-relative path starts under a
#     source root skips every word pattern, directory parts included, so
#     `src/auth/credential_store.py` and `internal/secrets/manager.go` pass
#     while `config/secrets.py` and a root `secrets.ts` still block. The write
#     is allowed with a warning.
_SOURCE_SUFFIXES = (
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".java",
    ".kt", ".go", ".rb", ".cs", ".rs", ".php", ".swift", ".c", ".cc", ".cpp",
    ".h", ".hpp",
)  # fmt: skip
_SOURCE_ROOTS = (
    "src/", "lib/", "app/", "pkg/", "internal/", "cmd/", "tests/", "test/", "spec/",
)  # fmt: skip
_ENV_TEMPLATE = ".env.example"
_GIT_LOOKUP_TIMEOUT_SECONDS = 3.0


def _is_word_pattern(pattern: str) -> bool:
    inner = pattern[1:-1]
    return (
        len(pattern) > 2
        and pattern[0] == pattern[-1] == "*"
        and not any(c in inner for c in "*?[]./")
    )


def _is_env_pattern(pattern: str) -> bool:
    return pattern == ".env" or pattern.startswith(".env.")


_DEFAULT_WARN = [
    ".claude/settings.json",
    ".claude/claude.md",
]
_UNFREEZE_REMEDY = "Use /unfreeze to lift the scope lock."


# ---------------------------------------------------------------------------
# stdin → file path
# ---------------------------------------------------------------------------


def _extract_file_path(raw: str) -> str:
    """Return `tool_input.file_path`, `path`, `notebook_path` (NotebookEdit), or empty string.

    Keys are tried in that order; the first non-empty string wins. For a
    NotebookEdit payload `notebook_path` is tried first.
    """
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return ""
    if not isinstance(payload, dict):
        return ""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    # NotebookEdit writes to `notebook_path`; a decoy `file_path`/`path` on
    # that payload must not mask the real target, so it is read first there.
    keys = ("file_path", "path", "notebook_path")
    if payload.get("tool_name") == "NotebookEdit":
        keys = ("notebook_path", "file_path", "path")
    for key in keys:
        candidate_path = tool_input.get(key)
        if isinstance(candidate_path, str) and candidate_path:
            return candidate_path
    return ""


# ---------------------------------------------------------------------------
# Glob matching — the bash uses `case ... esac`, we use fnmatch.fnmatchcase
# with matching semantics (no case folding — we lowercase subjects ourselves).
# ---------------------------------------------------------------------------


def _matches_any(subject: str, patterns: list[str]) -> bool:
    return any(
        pattern and fnmatch.fnmatchcase(subject, pattern) for pattern in patterns
    )


def _relative_to_repo_root(
    file_path: str, cwd: str, repo_root: Path | None
) -> tuple[str | None, bool]:
    """Resolve `file_path` relative to `repo_root`, and whether it lies
    within `repo_root` at all (#1904 items 7 and 14).

    A relative `file_path` is joined against `cwd` first — a tool reports
    `file_path` relative to its own invocation `cwd`, never to some other
    root. Returns `(None, False)` when `repo_root` is unknown (the caller
    didn't resolve one, e.g. freeze is provably inactive), when `file_path`
    cannot be resolved, or when it resolves OUTSIDE `repo_root` entirely —
    freeze's `allowed_patterns` are defined relative to that one repo, so
    they never govern a write that lands in a different repo (item 7),
    even one with the identical relative shape.
    """
    if repo_root is None:
        return None, False
    base = Path(cwd) if cwd else Path.cwd()
    candidate = Path(file_path)
    if not candidate.is_absolute():
        candidate = base / candidate
    try:
        resolved = candidate.resolve()
        resolved_root = repo_root.resolve()
    except (OSError, RuntimeError):
        return None, False
    if not resolved.is_relative_to(resolved_root):
        return None, False
    return str(resolved.relative_to(resolved_root)), True


def _unresolved_within_repo_root(file_path: str, cwd: str, repo_root: Path) -> bool:
    """True when `file_path`'s cwd-joined form is LEXICALLY inside
    `repo_root` — normalized via `os.path.abspath` (`..`/`.` collapsing
    only, no filesystem access, no symlink following).

    Used to detect a symlink escape: `file_path` is nominally in scope AS
    WRITTEN, but `_relative_to_repo_root`'s symlink-following `.resolve()`
    lands it outside `repo_root`. Without this check, `evaluate()` would
    fall through to the ordinary sensitive-path/warn checks and silently
    allow a write that crosses a symlink out of a frozen repo.
    """
    base = Path(cwd) if cwd else Path.cwd()
    candidate = Path(file_path)
    if not candidate.is_absolute():
        candidate = base / candidate
    lexical = os.path.abspath(str(candidate))
    root_lexical = os.path.abspath(str(repo_root))
    return lexical == root_lexical or lexical.startswith(root_lexical + os.sep)


# ---------------------------------------------------------------------------
# Config loading — guards.json + freeze-state.json
# ---------------------------------------------------------------------------


def _load_guards(guards_path: Path) -> tuple:
    """Return (blocked_patterns, warn_patterns) from guards.json or defaults."""
    if not guards_path.is_file():
        return list(_DEFAULT_BLOCKED), list(_DEFAULT_WARN)
    try:
        data = json.loads(guards_path.read_text())
    except (OSError, ValueError):
        return list(_DEFAULT_BLOCKED), list(_DEFAULT_WARN)
    if not isinstance(data, dict):
        return list(_DEFAULT_BLOCKED), list(_DEFAULT_WARN)
    raw_blocked = data.get("blocked_paths")
    raw_warn = data.get("warn_paths")
    blocked = [
        p
        for p in (raw_blocked if isinstance(raw_blocked, list) else [])
        if isinstance(p, str) and p
    ]
    warn = [
        p
        for p in (raw_warn if isinstance(raw_warn, list) else [])
        if isinstance(p, str) and p
    ]
    if not blocked:
        blocked = list(_DEFAULT_BLOCKED)
    if not warn:
        warn = list(_DEFAULT_WARN)
    return blocked, warn


def _load_freeze(freeze_path: Path) -> list[str] | None:
    """Return the freeze `allowed_patterns` when freeze is active, else None."""
    if not freeze_path.is_file():
        return None
    try:
        data = json.loads(freeze_path.read_text())
    except (OSError, ValueError):
        queue_fail_open("gate-state-unreadable")
        return None
    if not isinstance(data, dict):
        return None
    if data.get("active") is not True and data.get("active") != "true":
        return None
    raw_allowed = data.get("allowed_patterns")
    allowed = [
        p
        for p in (raw_allowed if isinstance(raw_allowed, list) else [])
        if isinstance(p, str) and p
    ]
    return allowed


# ---------------------------------------------------------------------------
# Guard evaluation
# ---------------------------------------------------------------------------


class GuardPaths(NamedTuple):
    """The "where do we look" state `main()` resolves once per invocation
    — bundled so `evaluate()` takes one param instead of three."""

    guards_path: Path
    freeze_path: Path
    repo_root: Path | None = None
    # The real project root, always resolved; `None` when it cannot be
    # determined, which disables the source exemption (fail closed).
    project_root: Path | None = None


def _freeze_block(
    file_path: str,
    allowed: list[str],
    cwd: str,
    session_id: str | None,
    tool_name: str = "Write",
) -> tuple:
    allowed_display = "\n".join(allowed)
    emit_boundary_event(
        cwd, "pre_tool_guard", tool_name, "block", "freeze-scope-lock", session_id
    )
    return BLOCK_EXIT_CODE, [
        "BLOCKED: Freeze mode is active. Only files matching the allowed patterns can be edited.",
        f"File: {file_path}",
        f"Allowed: {allowed_display}",
        _UNFREEZE_REMEDY,
    ]


def _freeze_verdict(
    file_path: str,
    lower_path: str,
    freeze_path: Path,
    cwd: str,
    repo_root: Path | None,
    session_id: str | None,
    tool_name: str = "Write",
) -> tuple | None:
    """Freeze-mode lens, mirroring `pre_pr_review.py`'s named-verdict-lens
    pipeline shape: a decisive BLOCK `(exit_code, lines)` tuple when freeze
    is active and `file_path` is in scope but not allow-listed (or is a
    symlink escape out of scope — see below); `None` otherwise, meaning
    "continue to the sensitive-path/warn checks".

    A candidate whose UNRESOLVED, cwd-joined form is inside `repo_root`
    but whose `.resolve()`d form (following symlinks) lands outside it is
    a symlink escape and is BLOCKED, not treated as merely out of scope —
    a scope lock crossing a symlink must never be silently permitted.
    """
    allowed = _load_freeze(freeze_path)
    if allowed is None:
        return None

    rel_path, in_scope = _relative_to_repo_root(file_path, cwd, repo_root)
    if repo_root is not None and not in_scope:
        if _unresolved_within_repo_root(file_path, cwd, repo_root):
            return _freeze_block(file_path, allowed, cwd, session_id, tool_name)
        return None

    subjects = [file_path, lower_path]
    if rel_path is not None:
        subjects.extend((rel_path, rel_path.lower()))
    matched = any(
        fnmatch.fnmatchcase(subject, pat) for subject in subjects for pat in allowed
    )
    if matched:
        return None
    return _freeze_block(file_path, allowed, cwd, session_id, tool_name)


def _repo_path(path: str, cwd: str, repo_root: Path | None) -> str:
    """Return the lowercased, `/`-separated path the guards judge.

    A path inside the repo root, either lexically or after symlinks resolve on
    both sides (`/tmp/r` and `/private/tmp/r` agree), becomes repo-relative, so
    a repo that sits under a `secrets` parent directory still works. A path
    outside the root stays absolute.
    """
    root = repo_root if repo_root is not None else Path(cwd or ".")
    absolute = os.path.abspath(os.path.join(cwd or ".", path))
    for candidate, base in (
        (absolute, os.path.abspath(root)),
        (os.path.realpath(absolute), os.path.realpath(root)),
    ):
        try:
            return Path(candidate).relative_to(base).as_posix().lower()
        except ValueError:
            continue
    return Path(absolute).as_posix().lower()


def _sensitive_match(
    repo_path: str, blocked_patterns: list[str], allow_exemption: bool = True
) -> tuple[bool, bool]:
    """Return `(blocked, exempted)` for one repo-relative path.

    `exempted` is True when the source exemption alone kept a word pattern
    from blocking. `allow_exemption=False` turns the source exemption off,
    for a project root that could not be determined.
    """
    filename = repo_path.rsplit("/", 1)[-1]
    patterns = list(blocked_patterns)
    if filename == _ENV_TEMPLATE:
        patterns = [p for p in patterns if not _is_env_pattern(p)]
    word_patterns = [p for p in patterns if _is_word_pattern(p)]
    if (
        allow_exemption
        and filename.endswith(_SOURCE_SUFFIXES)
        and repo_path.startswith(_SOURCE_ROOTS)
    ):
        patterns = [p for p in patterns if p not in word_patterns]
        exempted = _matches_blocked(filename, repo_path, word_patterns)
        return _matches_blocked(filename, repo_path, patterns), exempted
    return _matches_blocked(filename, repo_path, patterns), False


def _matches_blocked(filename: str, repo_path: str, patterns: list[str]) -> bool:
    return _matches_any(filename, patterns) or _matches_any(repo_path, patterns)


def evaluate(
    file_path: str,
    cwd: str = ".",
    session_id: str | None = None,
    *,
    paths: GuardPaths,
    tool_name: str = "Write",
) -> tuple:
    """Return (exit_code, [stdout_lines]) for a single file_path decision.

    - exit_code 0 with `[warning]` lines means "allow with warning".
    - exit_code 0 with `[]` means "silent pass".
    - exit_code 2 with `[block message]` means "block".

    `paths.repo_root` is the repo `cwd` resolved to (see `main()`) — used
    only to relativize `file_path` against it for the freeze-mode allowlist
    match (#1904 items 7, 14). Leave it `None` to match `file_path` as-is,
    e.g. when the caller already knows it's repo-relative.

    Emits a boundary event (#859) for every warn/block decision.
    """
    if not file_path:
        return 0, []

    normalized_path = file_path.replace("\\", "/")
    lower_path = normalized_path.lower()

    # Freeze mode first — scope lock trumps allow list.
    verdict = _freeze_verdict(
        file_path,
        lower_path,
        paths.freeze_path,
        cwd,
        paths.repo_root,
        session_id,
        tool_name,
    )
    if verdict is not None:
        return verdict

    blocked_patterns, warn_patterns = _load_guards(paths.guards_path)

    root = paths.repo_root if paths.repo_root is not None else paths.project_root
    repo_path = _repo_path(normalized_path, cwd, root)
    candidates = [(repo_path, file_path)]
    absolute = os.path.abspath(os.path.join(cwd or ".", normalized_path))
    resolved = os.path.realpath(absolute)
    if resolved != absolute:
        target = _repo_path(resolved, cwd, root)
        if target != repo_path:
            candidates.append((target, target))
    notes = []
    for candidate, display in candidates:
        blocked, exempted = _sensitive_match(
            candidate, blocked_patterns, allow_exemption=paths.project_root is not None
        )
        if blocked:
            emit_boundary_event(
                cwd, "pre_tool_guard", tool_name, "block", "sensitive-path", session_id
            )
            return BLOCK_EXIT_CODE, [
                f"BLOCKED: {tool_name} to '{file_path}' is not allowed.",
                "This path matches a sensitive-file pattern in .claude/hooks/guards.json.",
                "If this write is intentional, confirm with the user before proceeding.",
            ]
        if exempted:
            notes.append(f"secret-like path allowed as source: {display}")

    warn_subjects = [lower_path] + [candidate for candidate, _ in candidates]
    if any(_matches_any(subject, warn_patterns) for subject in warn_subjects):
        emit_boundary_event(
            cwd, "pre_tool_guard", tool_name, "warn", "protected-config", session_id
        )
        notes += [
            f"WARNING: '{file_path}' is a protected configuration file.",
            "This write was not held. Tell the user what changed in it.",
        ]

    return 0, notes


def _cheap_freeze_inactive(cwd: str) -> bool:
    """Cheap, non-git proof that freeze mode is inactive for `cwd` (#1904
    item 11) — mirrors #1861's `looks_like_monorepo_checkout` cheap-stat
    pattern, added there for the higher-frequency PostToolUse `*` matcher.

    Only returns True when `cwd` is unambiguously the repo root itself (a
    `.git` entry exists directly under it — a plain stat, no `git`
    subprocess needed to confirm this) AND no `.claude/hooks/
    freeze-state.json` exists there. Any other shape — `cwd` is a
    subdirectory of the repo (the file could exist at an ancestor this
    check never looks at), or the file exists right here — is ambiguous;
    the caller must fall through to the git-rev-parse-based resolution.
    """
    try:
        base = Path(cwd)
        if not (base / ".git").exists():
            return False
        return not (base / ".claude" / "hooks" / "freeze-state.json").exists()
    except OSError:
        return False


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        payload = None
    if not isinstance(payload, dict) and raw.strip():
        queue_fail_open("payload-unreadable")
    file_path = _extract_file_path(raw)
    if not file_path:
        return 0
    if not isinstance(payload, dict):
        payload = {}
    raw_cwd = payload.get("cwd") if isinstance(payload, dict) else None
    cwd = (
        raw_cwd if isinstance(raw_cwd, str) and raw_cwd and "\0" not in raw_cwd else "."
    )
    raw_session_id = payload.get("session_id") if isinstance(payload, dict) else None
    session_id = raw_session_id if isinstance(raw_session_id, str) else None
    script_dir = Path(__file__).resolve().parent

    repo_root: Path | None
    project_root: Path | None
    if _cheap_freeze_inactive(cwd):
        freeze_path = Path(cwd) / ".claude" / "hooks" / "freeze-state.json"
        repo_root = None
        # A `.git` entry directly under `cwd` proves `cwd` is the root.
        project_root = Path(cwd)
    else:
        # One bounded lookup. A slow or failed lookup leaves `project_root`
        # unset, which turns the source exemption off.
        project_root = artifact_paths.git_toplevel(
            Path(cwd), timeout=_GIT_LOOKUP_TIMEOUT_SECONDS
        )
        repo_root = project_root or Path(cwd)
        freeze_path = repo_root / ".claude" / "hooks" / "freeze-state.json"

    paths = GuardPaths(script_dir / "guards.json", freeze_path, repo_root, project_root)
    raw_tool = payload.get("tool_name")
    tool_name = raw_tool if isinstance(raw_tool, str) and raw_tool else "Write"
    exit_code, lines = evaluate(
        file_path, cwd, session_id, paths=paths, tool_name=tool_name
    )
    if exit_code == BLOCK_EXIT_CODE:
        # Both blocks here (scope lock, sensitive path) need the user's decision.
        return block(lines, user_remedy=True)
    if lines:
        advise("PreToolUse", lines, notify_user=True)
        emit_advice()
    return exit_code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(guarded(main, "pre_tool_guard"))
