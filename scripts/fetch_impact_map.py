#!/usr/bin/env python3
"""fetch_impact_map.py — download the impact map that main's scheduled job builds.

The pre-push hook narrows pytest with this map (scripts/ci-local.sh
--impact-select). A map built on a contributor's machine goes stale as main
moves, and a stale map makes every new file fall back to the full suite, so
.github/workflows/impact-map.yml rebuilds it daily and publishes it as the
``impact-map`` artifact. This script fetches the newest one with ``gh`` and
stores it where every worktree of this clone finds it.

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
from impact_tests import load_map

WORKFLOW = "impact-map.yml"
ARTIFACT = "impact-map"


def default_destination() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "agentic-dev-team" / "impact-map.json"


def _gh(*args: str) -> str:
    return subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=True, timeout=120
    ).stdout.strip()


def fetch(dest: Path) -> str:
    """Store the newest map at ``dest``. Return an error message, or "" on success."""
    if shutil.which("gh") is None:
        return "gh is not installed"
    try:
        run_id = _gh(
            "run",
            "list",
            "--workflow",
            WORKFLOW,
            "--branch",
            "main",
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
            return f"no successful {WORKFLOW} run on main"
        with tempfile.TemporaryDirectory() as tmp:
            _gh("run", "download", run_id, "--name", ARTIFACT, "--dir", tmp)
            downloaded = Path(tmp) / "impact-map.json"
            if load_map(downloaded) is None:
                return f"run {run_id} holds no valid impact-map.json"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(downloaded, dest)
    except subprocess.CalledProcessError as exc:
        return (exc.stderr or str(exc)).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    return ""


def main() -> int:
    dest = default_destination()
    error = fetch(dest)
    if error:
        print(f"fetch_impact_map: {error}", file=sys.stderr)
        return 1
    print(f"fetch_impact_map: stored {dest}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
