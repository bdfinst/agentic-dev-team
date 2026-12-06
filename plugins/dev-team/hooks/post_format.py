#!/usr/bin/env python3
"""post_format.py — Claude Code PostToolUse hook (Python port of post-format.sh).

Runs after Write and Edit tool calls. Auto-formats the changed file using the
appropriate formatter for the detected language. All formatter invocations are
best-effort — any failure is swallowed and the hook exits 0.

Input : JSON on stdin with `tool_input.file_path`.
Output: silent on success (all formatters redirect stdout/stderr to devnull);
        exits 0 even when a formatter is missing or fails.

When `DEVTEAM_POST_LINT=1` it does nothing: `post_lint` formats the file
itself before linting a file it will lint, because hooks matched to one event
run concurrently and two writers would race on the file.

Ported per docs/python-hook-contract.md — stdlib-only,.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

_HOOK_DIR = Path(__file__).resolve().parent
_LIB_DIR = _HOOK_DIR / "lib"
if str(_HOOK_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOK_DIR))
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


# A hung formatter must not stall the edit.
_FORMAT_TIMEOUT_SECONDS = 60


def _run(argv: list[str]) -> None:
    """Best-effort formatter invocation — swallow all errors, discard output."""
    # command not on PATH — bash `command -v` guards it, we just skip
    with contextlib.suppress(subprocess.TimeoutExpired, FileNotFoundError, OSError):
        subprocess.run(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=_FORMAT_TIMEOUT_SECONDS,
        )


def _extract_file_path(raw: str) -> str | None:
    """Return `tool_input.file_path` from the JSON stdin, or None."""
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None
    tool_input = payload.get("tool_input") or {}
    file_path = tool_input.get("file_path")
    if not file_path or not isinstance(file_path, str):
        return None
    return file_path


_JS_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}


def _python_formatter(file_path: str) -> str | None:
    """Formatter the nearest project config selects ("black"/"ruff"), or None.

    Walks up past a `pyproject.toml` that names no formatter; stops at the
    repository root (`.git`).
    """
    for directory in Path(file_path).resolve().parents:
        pyproject = directory / "pyproject.toml"
        text = ""
        if pyproject.is_file():
            try:
                text = pyproject.read_text(encoding="utf-8")
            except OSError:
                text = ""
        if "[tool.black]" in text:
            return "black"
        if (
            "[tool.ruff" in text
            or (directory / "ruff.toml").is_file()
            or (directory / ".ruff.toml").is_file()
        ):
            return "ruff"
        if (directory / ".git").exists():
            return None
    return None


_PRETTIER_CONFIGS = (
    ".prettierrc",
    ".prettierrc.json",
    ".prettierrc.yaml",
    ".prettierrc.yml",
    ".prettierrc.js",
    ".prettierrc.cjs",
    ".prettierrc.mjs",
    ".prettierrc.toml",
    "prettier.config.js",
    "prettier.config.cjs",
    "prettier.config.mjs",
)
_ESLINT_CONFIGS = (
    ".eslintrc",
    ".eslintrc.json",
    ".eslintrc.js",
    ".eslintrc.cjs",
    ".eslintrc.yaml",
    ".eslintrc.yml",
    "eslint.config.js",
    "eslint.config.mjs",
    "eslint.config.cjs",
    "eslint.config.ts",
)


def _js_tools(file_path: str) -> tuple[bool, bool]:
    """(prettier configured, eslint configured) for the file's project.

    Walks up to the repository root (`.git`), combining every level: in a
    monorepo the package's own `package.json` need not repeat the root's
    config. Prettier is never assumed: an unconfigured project never opted in.
    """
    prettier = eslint = False
    for directory in Path(file_path).resolve().parents:
        prettier = prettier or any((directory / n).is_file() for n in _PRETTIER_CONFIGS)
        eslint = eslint or any((directory / n).is_file() for n in _ESLINT_CONFIGS)
        manifest = directory / "package.json"
        if manifest.is_file():
            try:
                pkg = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pkg = {}
            if isinstance(pkg, dict):
                deps = {
                    **(pkg.get("devDependencies") or {}),
                    **(pkg.get("dependencies") or {}),
                }
                prettier = prettier or "prettier" in pkg or "prettier" in deps
                eslint = eslint or "eslintConfig" in pkg
        if (directory / ".git").exists():
            break
    return prettier, eslint


def _python_argv(formatter: str | None, file_path: str) -> list[str] | None:
    """Decision table. Never `ruff check --fix`: it deletes imports the
    author kept. black configured -> black, else ruff; ruff configured ->
    ruff only; no config -> ruff, else black."""
    have_black = shutil.which("black") is not None
    have_ruff = shutil.which("ruff") is not None
    if formatter == "black":
        if have_black:
            return ["black", file_path]
        return ["ruff", "format", file_path] if have_ruff else None
    if formatter == "ruff":
        return ["ruff", "format", file_path] if have_ruff else None
    if have_ruff:
        return ["ruff", "format", file_path]
    return ["black", file_path] if have_black else None


def format_file(file_path: str) -> None:
    """Dispatch to the formatter that matches `file_path`'s extension."""
    suffix = Path(file_path).suffix.lower()

    if suffix in _JS_SUFFIXES:
        if shutil.which("npx"):
            prettier, eslint = _js_tools(file_path)
            if prettier:
                _run(["npx", "--no-install", "prettier", "--write", file_path])
            if eslint:
                _run(["npx", "--no-install", "eslint", "--fix", file_path])
        return

    if suffix == ".py":
        argv = _python_argv(_python_formatter(file_path), file_path)
        if argv:
            _run(argv)
        return

    if suffix == ".go":
        if shutil.which("gofmt"):
            _run(["gofmt", "-w", file_path])
        return

    if suffix == ".rs":
        if shutil.which("rustfmt"):
            _run(["rustfmt", file_path])
        return

    if suffix == ".rb":
        if shutil.which("bundle"):
            _run(["bundle", "exec", "rubocop", "-A", file_path])
        return

    if suffix == ".java":
        if shutil.which("google-java-format"):
            _run(["google-java-format", "-i", file_path])
        return

    if suffix == ".kt":
        if shutil.which("ktlint"):
            _run(["ktlint", "-F", file_path])
        return

    if suffix == ".cs":
        if shutil.which("dotnet"):
            _run(["dotnet", "format", "--include", file_path])
        return


def format_payload(payload: object) -> None:
    """Format the file a PostToolUse payload names, when it exists."""
    if not isinstance(payload, dict):
        return
    file_path = (payload.get("tool_input") or {}).get("file_path")
    if isinstance(file_path, str) and file_path and Path(file_path).is_file():
        format_file(file_path)


def _lint_will_format(raw: str) -> bool:
    """True when post_lint is enabled and will lint (and so format) this file.
    Any doubt returns False: formatting twice beats not formatting."""
    try:
        import post_lint  # type: ignore[import-not-found]  # sibling hook

        payload = json.loads(raw)
        return bool(post_lint.will_lint(payload))
    except Exception:  # noqa: BLE001 - fall back to formatting here
        return False


def main() -> int:
    # With lint on, post_lint formats first and then lints, in one process:
    # hooks matched to one event run concurrently and would race on the file.
    raw = sys.stdin.read()
    if os.environ.get("DEVTEAM_POST_LINT") == "1" and _lint_will_format(raw):
        return 0
    file_path = _extract_file_path(raw)
    if file_path and Path(file_path).is_file():
        format_file(file_path)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(guarded(main, "post_format", on_error=0))
