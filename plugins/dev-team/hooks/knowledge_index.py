#!/usr/bin/env python3
"""knowledge_index — Claude Code PostToolUse hook (Python port).

Python port of hooks/knowledge-index.sh (#580 / #572 Cluster A dependent).

When an Edit or Write touches a path `knowledge_index_paths.is_corpus_path()`
recognizes as a rebuild trigger (knowledge/*.md, skills/*/SKILL.md, or
skills/*/references/*.md — see that module's docstring for why references/
files trigger a rebuild without being index entries themselves),
regenerate plugins/dev-team/knowledge/index.json by invoking
hooks/lib/build_knowledge_index.py directly (overridable via
KNOWLEDGE_INDEX_BUILDER; a non-`.py` override runs under `bash`, used only
as a test seam — there is no shipped `.sh` builder to fall back to).

Contract (docs/python-hook-contract.md):
    Input : PostToolUse JSON on stdin
    Output: a failed rebuild, and each `warning:` line the builder prints, as
            hook JSON on stdout every time; a clean rebuild and any other
            edit are silent
    Exit  : always 0 (fail-open — never blocks an Edit)

Env seams (TEST-ONLY):
    KNOWLEDGE_INDEX_BUILDER  override the builder path

Stdlib-only.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_HOOK_DIR = Path(__file__).resolve().parent
_LIB_DIR = _HOOK_DIR / "lib"

# Import the shared corpus predicate from the ported Cluster A lib (#575).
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


try:
    from hook_output import advise, emit_advice  # type: ignore[import-not-found]
    from knowledge_index_paths import is_corpus_path  # type: ignore[import-not-found]
    from stdin_json import read_stdin_json  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    # Fail-open: if the shared lib is missing (should never happen in a
    # correctly installed plugin), treat every path as non-corpus and
    # exit silently.
    def advise(*_args, **_kwargs) -> bool:  # type: ignore[misc]
        return False

    def emit_advice() -> None:  # type: ignore[misc]
        return None

    def is_corpus_path(_: str) -> bool:  # type: ignore[misc]
        return False

    def read_stdin_json():  # type: ignore[misc]
        return None


def main() -> int:
    payload = read_stdin_json()
    if payload is None:
        # Malformed/empty input — fail-open.
        return 0

    tool_name = str(payload.get("tool_name") or "")
    if tool_name not in ("Edit", "Write"):
        return 0

    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return 0
    file_path = str(tool_input.get("file_path") or "")
    if not file_path:
        return 0
    if not is_corpus_path(file_path):
        return 0

    builder = os.environ.get(
        "KNOWLEDGE_INDEX_BUILDER",
        str(_LIB_DIR / "build_knowledge_index.py"),
    )

    # Dispatch on filename extension so tests can inject a bash fake via
    # KNOWLEDGE_INDEX_BUILDER=/path/to/fake-builder.sh, while production uses
    # the Python builder directly.
    argv = [sys.executable, builder] if builder.endswith(".py") else ["bash", builder]

    # Rebuild. Capture stderr so we can summarize on failure.
    try:
        completed = subprocess.run(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=False,
        )
    except (FileNotFoundError, OSError) as exc:
        advise("PostToolUse", [f"[knowledge-index] rebuild failed: {exc}"])
        emit_advice()
        return 0

    stderr_text = (completed.stderr or b"").decode("utf-8", errors="replace")
    if completed.returncode == 0:
        # A clean rebuild needs no action, so it is not announced. Forward the
        # builder's own warnings (e.g. a refused symlink or escaping include
        # target — see build_knowledge_index.py's resolve_contained_target)
        # even on a successful build. A refused include target is a different
        # event class from an ordinary authoring mistake and must stay visible.
        for line in stderr_text.splitlines():
            if line.startswith("warning:"):
                advise("PostToolUse", [f"[knowledge-index] {line}"])
    else:
        first_line = stderr_text.splitlines()[0] if stderr_text.strip() else "unknown"
        advise("PostToolUse", [f"[knowledge-index] rebuild failed: {first_line}"])
    emit_advice()

    return 0


if __name__ == "__main__":
    sys.exit(guarded(main, "knowledge_index", on_error=0))
