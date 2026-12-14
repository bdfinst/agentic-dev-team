"""Shared mutmut 3.x contract: invocation, version check, scoping, and results.

mutmut 3 mutates a copy of the project under ``mutants/``, never the real
source files, and takes its configuration from ``[tool.mutmut]``
(``pyproject.toml``) or ``[mutmut]`` (``setup.cfg``). It has no report export
with file and line, so results come from the ``mutants/**/*.meta`` files.

Used by the mutation gate adapter and the mutation-testing skill scripts.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

# First release whose result files record each mutant's source line.
MIN_VERSION = (3, 9)
MIN_VERSION_TEXT = ".".join(map(str, MIN_VERSION))
INSTALL_HINT = f'uv tool install "mutmut>={MIN_VERSION_TEXT}"'
MUTANTS_DIR = "mutants"
LOCK_DIR = ".mutmut.lock"
# Statuses that mean no test killed the mutant.
UNKILLED_STATUSES = ("Survived", "NoCoverage")

_VERSION_RE = re.compile(r"version\s+(\d+)\.(\d+)")
_VERSION_TIMEOUT_S = 60
_LOCK_POLL_INTERVAL_S = 0.1

# mutmut's per-mutant exit codes, mapped to the Stryker status vocabulary the
# report module scores. Like mutmut, an unlisted code counts as suspicious.
_STATUS_BY_EXIT_CODE = {
    0: "Survived",
    1: "Killed",
    3: "Killed",
    35: "Killed",  # suspicious
    37: "Killed",  # caught by the type checker
    -9: "Killed",  # segfault or hard kill
    -11: "Killed",
    5: "NoCoverage",
    33: "NoCoverage",
    24: "Timeout",
    -24: "Timeout",
    36: "Timeout",
    152: "Timeout",
    255: "Timeout",
}
# Not checked, interrupted, and skipped are not results.
_NON_RESULT_CODES = (None, 2, 34)


class ResultsLocked(OSError):
    """Another run holds this checkout's ``mutants/`` directory."""


def argv() -> list[str]:
    """Return the argv prefix: the ``mutmut`` script, else ``-m mutmut``."""
    if shutil.which("mutmut") is not None:
        return ["mutmut"]
    return [sys.executable, "-m", "mutmut"]


def installed_version() -> tuple[int, int] | None:
    """Return ``(major, minor)`` of the installed mutmut, or None if absent.

    mutmut 3 loads its configuration before it parses arguments, so the probe
    runs in a scratch directory that has a guessable ``src/``. mutmut 2 has no
    ``--version`` flag, only a ``version`` subcommand.
    """
    with tempfile.TemporaryDirectory(prefix="mutmut-probe-") as scratch:
        Path(scratch, "src").mkdir()
        for probe in ("--version", "version"):
            try:
                proc = subprocess.run(
                    [*argv(), probe],
                    cwd=scratch,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=_VERSION_TIMEOUT_S,
                )
            except (OSError, subprocess.TimeoutExpired):
                return None
            match = _VERSION_RE.search(proc.stdout or "")
            if proc.returncode == 0 and match:
                return int(match[1]), int(match[2])
    return None


def version_problem() -> str | None:
    """Return why the installed mutmut cannot be used, or None when it can."""
    version = installed_version()
    if version is None:
        return f"mutmut not installed. Run /setup, or: {INSTALL_HINT}"
    if version < MIN_VERSION:
        found = ".".join(map(str, version))
        return (
            f"mutmut {found} is not supported; {MIN_VERSION_TEXT} or later is "
            f"required: {INSTALL_HINT}"
        )
    return None


def mutant_filter(source_file: str) -> str:
    """Return the ``mutmut run`` argument that limits a run to one file."""
    parts = list(Path(source_file).with_suffix("").parts)
    if parts[:1] == ["src"]:
        parts = parts[1:]
    if parts[-1:] == ["__init__"]:
        return ".".join([*parts[:-1], "x*"])
    return ".".join([*parts, "*"])


@contextlib.contextmanager
def _locked(root: Path, timeout: float) -> Iterator[None]:
    """Hold the one-run-per-checkout lock; ``mkdir`` is atomic on every OS."""
    lock_dir = root / LOCK_DIR
    deadline = time.monotonic() + timeout
    while True:
        try:
            lock_dir.mkdir()
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise ResultsLocked(
                    f"another mutmut run holds {lock_dir} (waited {timeout}s); "
                    "remove the directory if no run is in flight"
                ) from None
            time.sleep(_LOCK_POLL_INTERVAL_S)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock_dir.rmdir()


@contextlib.contextmanager
def fresh_results(root: Path, *, lock_timeout: float = 0) -> Iterator[None]:
    """Give one run an empty ``root/mutants``, then put back what was there.

    An existing ``mutants/`` (the user's own results, or a directory of that
    name) is moved aside, never deleted. Whatever the run writes is removed,
    complete or not: it holds a copy of the tests that a later bare pytest run
    would collect. The saved name starts with a dot so pytest skips it.

    One run per checkout: raises :class:`ResultsLocked` when another run still
    holds the directory after ``lock_timeout`` seconds.
    """
    mutants = root / MUTANTS_DIR
    saved = root / f".{MUTANTS_DIR}-saved-{os.getpid()}"
    with _locked(root, lock_timeout):
        had_previous = os.path.lexists(mutants)
        if had_previous:
            mutants.rename(saved)
        try:
            yield
        finally:
            shutil.rmtree(mutants, ignore_errors=True)
            if had_previous:
                saved.rename(mutants)


def source_key(root: Path, source_file: str) -> str:
    """Return ``source_file`` as results name it: relative to ``root``."""
    path = Path(source_file)
    if path.is_absolute():
        path = path.resolve().relative_to(root.resolve())
    return path.as_posix()


def _load_meta(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_results(root: Path) -> dict:
    """Return the last run as ``{"files": {path: {"mutants": [...]}}}``.

    A missing or unreadable result set gives an empty ``files`` map.
    """
    mutants_dir = root / MUTANTS_DIR
    files: dict[str, dict] = {}
    for meta_path in sorted(mutants_dir.rglob("*.meta")):
        meta = _load_meta(meta_path)
        spans = meta.get("source_span_by_key") or {}
        source = meta_path.relative_to(mutants_dir).with_suffix("").as_posix()
        # mutants/ also holds copies of the tests, whose fixtures may include
        # .meta files; a real result file names a source file of the project.
        if not (root / source).is_file():
            continue
        for key, code in (meta.get("exit_code_by_key") or {}).items():
            if code in _NON_RESULT_CODES:
                continue
            status = _STATUS_BY_EXIT_CODE.get(code, "Killed")
            span = spans.get(key)
            files.setdefault(source, {"mutants": []})["mutants"].append(
                {
                    "id": key,
                    "mutatorName": "mutmut",
                    "status": status,
                    "location": {"start": {"line": span[0] if span else None}},
                    "replacement": "",
                }
            )
    return {"files": files}
