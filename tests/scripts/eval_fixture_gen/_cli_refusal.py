"""Run the generator CLI against a refused site and report what it left behind.

`generate()` builds a case in memory and never writes, so a test that calls it
cannot show that a refusal leaves the corpus alone. The CLI is what writes, so
it is the thing to run.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen import main as generator_main


def tree_snapshot(root: Path) -> dict[str, bytes | None]:
    """Every path under `root`, relative, with each file's bytes (None for a directory)."""
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


def refuse_through_cli(
    fixtures: Path,
    expected: Path,
    seed: str,
    kind: str,
    index: int | None,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str, bool]:
    """Run the CLI; return its exit code, its stderr, and whether any path or file content changed."""
    before = (tree_snapshot(fixtures), tree_snapshot(expected))
    argv = [
        "--seed",
        seed,
        "--mutation",
        kind,
        "--fixtures-dir",
        str(fixtures),
        "--expected-dir",
        str(expected),
    ]
    if index is not None:
        argv += ["--index", str(index)]
    code = generator_main(argv)
    after = (tree_snapshot(fixtures), tree_snapshot(expected))
    return code, capsys.readouterr().err, after != before
