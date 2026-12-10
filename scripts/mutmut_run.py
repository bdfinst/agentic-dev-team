#!/usr/bin/env python3
"""Mutation-test one module of this repository with mutmut 3.

mutmut 3 names a mutant after its file path and rejects a run when tests
import the module under another name. This repository imports modules through
``sys.path`` inserts (``plugins/dev-team`` cannot be a dotted package), so this
wrapper strips the import root from mutmut's mutant names. That replaces one
mutmut internal, which is why the version is pinned exactly.

The run happens in a throwaway copy of the working tree; the checkout is not
written to.

Usage:
    uv run --no-project --with mutmut==3.10.0 --with-requirements \\
        requirements-dev.txt python scripts/mutmut_run.py \\
        plugins/dev-team/hooks/lib/mutmut3.py \\
        plugins/dev-team/tests/hooks/test_mutmut_adapter.py

``--import-root`` is the directory the tests put on ``sys.path``; it defaults
to the module's own directory.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_HOOKS_LIB = REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
PINNED_VERSION = "3.10.0"
_PREFIX_ENV = "MUTMUT_IMPORT_PREFIX"


def import_prefix(import_root: str) -> str:
    """Return the dotted prefix mutmut puts in front of the import name."""
    parts = Path(import_root).parts
    return "".join(f"{part}." for part in parts)


def build_config(source: str, tests: list[str], top_level: list[str]) -> str:
    """Return the ``setup.cfg`` that limits mutmut to one module."""

    def block(key: str, values: list[str]) -> str:
        return f"{key}=\n" + "".join(f"    {value}\n" for value in values)

    return (
        "[mutmut]\n"
        + block("source_paths", [source])
        + block("pytest_add_cli_args_test_selection", tests)
        + block("also_copy", top_level)
    )


def copy_tree(root: Path, destination: Path) -> list[str]:
    """Copy tracked and untracked-but-not-ignored files; return top entries."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout.decode()
    top_level: set[str] = set()
    for name in filter(None, listed.split("\0")):
        source = root / name
        if not source.exists():
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target, follow_symlinks=False)
        top_level.add(Path(name).parts[0])
    return sorted(top_level)


def _run_patched_mutmut(mutmut_args: list[str]) -> None:
    """Run the mutmut CLI with import-root-relative mutant names."""
    import mutmut.__main__ as cli_module
    from mutmut.mutation import file_mutation
    from mutmut.utils import format_utils

    prefix = os.environ[_PREFIX_ENV]
    original = format_utils.get_mutant_name

    def get_mutant_name(relative_source_path: Path, mutant_method_name: str) -> str:
        return original(relative_source_path, mutant_method_name).removeprefix(prefix)

    for module in (format_utils, file_mutation, cli_module):
        module.get_mutant_name = get_mutant_name
    sys.argv = ["mutmut", *mutmut_args]
    cli_module.cli()


def _summary(results: dict) -> tuple[dict[str, int], list[str]]:
    counts: dict[str, int] = {}
    survivors: list[str] = []
    for file, info in results["files"].items():
        for mutant in info["mutants"]:
            status = mutant["status"]
            counts[status] = counts.get(status, 0) + 1
            if status != "Killed":  # timeouts are listed too
                line = mutant["location"]["start"]["line"]
                survivors.append(f"{status} {file}:{line} {mutant['id']}")
    return counts, survivors


def run(source: str, tests: list[str], import_root: str, jobs: int | None) -> int:
    found = importlib.metadata.version("mutmut")
    if found != PINNED_VERSION:
        print(f"mutmut {PINNED_VERSION} required, found {found}", file=sys.stderr)
        return 2
    # Imported here, not at module top: the mutmut child process runs this file
    # too, and a preloaded module would never be re-imported from the mutated
    # copy.
    sys.path.insert(0, str(_HOOKS_LIB))
    import mutmut3

    with tempfile.TemporaryDirectory(prefix="mutmut-repo-") as scratch:
        work = Path(scratch)
        top_level = copy_tree(REPO_ROOT, work)
        (work / "setup.cfg").write_text(build_config(source, tests, top_level))
        args = [sys.executable, str(Path(__file__).resolve()), "--mutmut", "run"]
        if jobs is not None:
            args += ["--max-children", str(jobs)]
        start = time.monotonic()
        proc = subprocess.run(
            args,
            cwd=work,
            env={**os.environ, _PREFIX_ENV: import_prefix(import_root)},
            check=False,
        )
        elapsed = time.monotonic() - start
        counts, survivors = _summary(mutmut3.read_results(work))
    for line in survivors:
        print(line)
    print(f"results={counts} seconds={elapsed:.1f}")
    return proc.returncode if counts else proc.returncode or 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--mutmut"]:
        _run_patched_mutmut(argv[1:])
        return 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", help="repo-relative module to mutate")
    parser.add_argument("tests", nargs="+", help="repo-relative test paths")
    parser.add_argument("--import-root")
    parser.add_argument("--jobs", type=int, help="parallel workers")
    args = parser.parse_args(argv)
    import_root = args.import_root or str(Path(args.source).parent)
    return run(args.source, args.tests, import_root, args.jobs)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
