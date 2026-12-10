#!/usr/bin/env python3
"""fetch_impact_map.py — download the impact map that main's scheduled job builds.

The pre-push hook narrows pytest with this map (scripts/ci-local.sh
--impact-select). A map built on a contributor's machine goes stale as main
moves, and a stale map makes every new file fall back to the full suite, so
.github/workflows/impact-map.yml rebuilds it daily and publishes it as the
``impact-map`` artifact. This script fetches the newest one with ``gh`` and
stores it where every worktree of this clone finds it
(impact_tests.shared_map_path).

Exit 0 when a valid map was stored, 1 otherwise. Best effort: dev-setup.sh
only warns on failure, because without a map the hook runs the full suite.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from impact_tests import MAP_FILENAME, load_map, shared_map_path

WORKFLOW = "impact-map.yml"
ARTIFACT = "impact-map"
BUILD_BRANCH = "main"
GH_TIMEOUT_SECONDS = 120
EXIT_STORED = 0
EXIT_NOT_STORED = 1


def _gh(*args: str) -> str:
    return subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=GH_TIMEOUT_SECONDS,
    ).stdout.strip()


def _replace_atomically(source: Path, dest: Path) -> None:
    """Publish ``source`` at ``dest`` so a concurrent reader sees old or new.

    Every worktree's pre-push reads ``dest``. A copy in place would let one of
    them read a half-written file; a rename within one directory cannot.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    handle, staging = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.")
    os.close(handle)
    try:
        shutil.copyfile(source, staging)
        os.replace(staging, dest)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def store_latest_map(dest: Path) -> str | None:
    """Store the newest published map at ``dest``. Return why not, or None."""
    if shutil.which("gh") is None:
        return "gh is not installed"
    try:
        run_id = _gh(
            "run",
            "list",
            "--workflow",
            WORKFLOW,
            "--branch",
            BUILD_BRANCH,
            "--status",
            "success",
            "--limit",
            "1",
            "--json",
            "databaseId",
            "--jq",
            ".[0].databaseId",
        )
        if not run_id:
            return f"no successful {WORKFLOW} run on {BUILD_BRANCH}"
        with tempfile.TemporaryDirectory() as tmp:
            _gh("run", "download", run_id, "--name", ARTIFACT, "--dir", tmp)
            downloaded = Path(tmp) / MAP_FILENAME
            if load_map(downloaded) is None:
                return f"run {run_id} holds no valid {MAP_FILENAME}"
            _replace_atomically(downloaded, dest)
    except subprocess.CalledProcessError as exc:
        return (exc.stderr or str(exc)).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    return None


def main() -> int:
    dest = shared_map_path()
    failure = store_latest_map(dest)
    if failure is not None:
        print(f"fetch_impact_map: {failure}", file=sys.stderr)
        return EXIT_NOT_STORED
    print(f"fetch_impact_map: stored {dest}")
    return EXIT_STORED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
