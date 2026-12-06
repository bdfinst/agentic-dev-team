#!/usr/bin/env python3
"""Python port of hooks/version-check.sh (#609 / #572 Phase 3).

Claude Code PostToolUse hook — checks once per day whether the plugin repo
has upstream updates. If updates are available, delivers a notice suggesting
`/upgrade`.

Contract (docs/python-hook-contract.md):
    Input : PostToolUse JSON on stdin (`cwd` locates the once-per-day state)
    Output: Update notice as hook JSON on stdout, shown to the model and the
            developer once per UTC day, or nothing if up-to-date. A repeat run on
            the same day writes nothing.
    Cache : /tmp/adt-version-check-<UTC date> — daily cache prevents
            repeated checks
    Exit  : Always 0 (advisory, never blocks)

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it

    def guarded(main, hook, on_error=None):
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error


from hook_output import advise, emit_advice  # type: ignore[import-not-found]
from stdin_json import read_stdin_json  # type: ignore[import-not-found]


def _cache_dir() -> Path:
    """Mirror the .sh's hard-coded `/tmp` for the daily cache path.

    The bash script writes to `/tmp/adt-version-check-<date>` unconditionally
    — no `${TMPDIR:-/tmp}` fallback. Windows Git Bash treats `/tmp` as the
    MSYS-mounted temp directory, so the same literal is portable across the
    three platforms this port targets. Byte-parity with the .sh requires
    the same literal here.

    ``DEV_TEAM_VERSION_CHECK_CACHE_DIR``, when set, overrides this — a
    test-only escape hatch (#1574) so pytest can give each worker/run its
    own cache path instead of racing on the one real, shared `/tmp` file.
    Production callers never set it, so real behavior is unchanged.
    """
    override = os.environ.get("DEV_TEAM_VERSION_CHECK_CACHE_DIR")
    return Path(override) if override else Path("/tmp")


def _today_cache_file() -> Path:
    # UTC, the same clock `advise(daily=True)` keys the notice on, so the cache
    # file and the once-per-day suppression turn over at the same moment.
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return _cache_dir() / f"adt-version-check-{today}"


def _plugin_dir() -> Path:
    """The plugin's repo root — one level up from hooks/."""
    return Path(__file__).resolve().parent.parent


def _git(args, cwd: Path, timeout: float = 5.0):
    """Run git with the given args and cwd, capturing output. Returns the
    CompletedProcess; caller inspects returncode. Any FileNotFoundError
    (git absent) or timeout returns None."""
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None


def _is_git_repo(plugin_dir: Path) -> bool:
    r = _git(["rev-parse", "--is-inside-work-tree"], plugin_dir, timeout=2.0)
    return r is not None and r.returncode == 0


def _default_branch(plugin_dir: Path) -> str:
    r = _git(["symbolic-ref", "refs/remotes/origin/HEAD"], plugin_dir, timeout=2.0)
    if r is None or r.returncode != 0:
        return "main"
    ref = r.stdout.strip()
    # Strip the `refs/remotes/origin/` prefix if present.
    prefix = "refs/remotes/origin/"
    if ref.startswith(prefix):
        return ref[len(prefix) :]
    return ref or "main"


def _fetch(plugin_dir: Path, timeout: float = 5.0) -> bool:
    """Fetch quietly with a short timeout. Returns True on success."""
    r = _git(["fetch", "origin", "--quiet"], plugin_dir, timeout=timeout)
    return r is not None and r.returncode == 0


def _commits_behind(plugin_dir: Path, branch: str) -> int:
    r = _git(
        ["rev-list", "--count", f"HEAD..origin/{branch}"],
        plugin_dir,
        timeout=2.0,
    )
    if r is None or r.returncode != 0:
        return 0
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 0


def main() -> int:
    payload = read_stdin_json() or {}

    cache_file = _today_cache_file()
    if cache_file.is_file():
        # Already checked today.
        return 0

    plugin_dir = _plugin_dir()

    if not _is_git_repo(plugin_dir):
        # Not a git repo (vendored copy) — skip silently but cache.
        try:
            cache_file.touch()
        except OSError:
            pass
        return 0

    if not _fetch(plugin_dir):
        # Network too slow / fetch failed — skip silently, don't cache so it
        # retries later.
        return 0

    branch = _default_branch(plugin_dir)
    behind = _commits_behind(plugin_dir, branch)

    if behind > 0:
        msg = (
            f"📦 dev-team@bfinster: {behind} update(s) available. "
            "Run /upgrade to update."  # human-facing: shown to the user
        )
        try:
            cache_file.touch()
        except OSError:
            pass
        advise(
            "PostToolUse",
            [msg],
            once_key="update",
            notify_user=True,
            daily=True,
            payload=payload,
        )
        emit_advice()
    else:
        # Up to date — cache empty result so subsequent same-day fires skip.
        try:
            cache_file.touch()
        except OSError:
            pass

    return 0


if __name__ == "__main__":
    raise SystemExit(guarded(main, "version_check"))
