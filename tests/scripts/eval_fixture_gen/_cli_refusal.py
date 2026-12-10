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


def tree_listing(root: Path) -> list[str]:
    """Every path under `root`, relative and sorted."""
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def refuse_through_cli(
    fixtures: Path,
    expected: Path,
    seed: str,
    kind: str,
    index: int | None,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str, bool]:
    """Run the CLI; return its exit code, its stderr, and whether any file was added."""
    before = (tree_listing(fixtures), tree_listing(expected))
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
    after = (tree_listing(fixtures), tree_listing(expected))
    return code, capsys.readouterr().err, after != before
