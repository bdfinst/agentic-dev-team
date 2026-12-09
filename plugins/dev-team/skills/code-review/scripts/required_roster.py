#!/usr/bin/env python3
"""The review-lens roster a diff requires: one computation, two callers.

`/code-review` step 3 dispatches this roster, and the PR review gate
(`hooks/pre_pr_review.py`, through `hooks/lib/review_roster_coverage.py`)
requires every lens in it to have been dispatched. Both call this module,
so the panel a review runs and the panel the gate checks cannot drift.

The roster is `select_lenses.py`'s Scope-eligible lenses, narrowed in order
by step 3's three deterministic gates:

1. change shape (`change_shape.py`): low-yield lenses on a diff with no
   runtime surface, and the prose-only skips.
2. change size (`change_size.py`): on a fast-path diff, every
   `Scope: always` lens not in `keepAgents`.
3. diff signal (`change_impact.py`): `arch-review` and
   `concurrency-review` when the diff proves their subject absent.

Not included: lenses step 3 adds on top by other rules (the manifest-
governed framework-reactivity lenses and the SQL detector's `sql-review`).
`--force` and `--agent <name>` bypass the gates; a forced review dispatches
a superset of this roster.

`required_roster()` returns `None`, never a short roster, when the resolver
cannot read its registry or a file list. Stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_PLUGIN_ROOT = _HERE.parents[2]
for _path in (_HERE, _PLUGIN_ROOT / "scripts", _PLUGIN_ROOT / "hooks" / "lib"):
    if str(_path) not in sys.path:
        sys.path.append(str(_path))

import change_impact
import change_shape
import change_size
import name_status  # type: ignore[import-not-found]
import select_lenses  # type: ignore[import-not-found]

# Resolver warnings that mean the roster is incomplete, not merely annotated.
_UNREADABLE_PREFIXES = (
    "unreadable-registry:",
    "unreadable-files-from:",
    "unreadable-added-from:",
)


def _scope_always_lenses() -> set[str]:
    roster, _warnings = select_lenses.build_review_roster(
        _PLUGIN_ROOT / "agents", _PLUGIN_ROOT / "knowledge" / "agent-registry.md"
    )
    return {name for name, scope, _ in roster if scope == select_lenses.SCOPE_ALWAYS}


def required_roster(
    files: list[str],
    added: list[str] | None,
    numstat: str,
    patch: str,
    root: str | None = None,
) -> dict | None:
    """`{"lenses": [...], "skipped": {lens: gate}}` for a diff, or `None`.

    `files`/`added` come from `git diff --name-status`, `numstat` from
    `git diff --numstat`, `patch` from `git diff --no-color`, all over the
    same range. `added=None` means no change-type data: added-only lenses
    then match like plain globs (the resolver's fail-safe widening).
    """
    lenses, warnings = select_lenses.resolve_lenses(
        files, None if added is None else set(added), root=root
    )
    if any(w.startswith(_UNREADABLE_PREFIXES) for w in warnings):
        return None

    skipped: dict[str, str] = {}
    for lens in change_shape.lenses_to_skip(files):
        skipped.setdefault(lens, "change-shape")
    size = change_size.evaluate(numstat.splitlines())
    if size["qualifiesForFastPath"]:
        for lens in _scope_always_lenses() - set(size["keepAgents"]):
            skipped.setdefault(lens, "change-size")
    for lens in change_impact.evaluate(patch, extra_files=files)["skipLenses"]:
        skipped.setdefault(lens, "diff-signal")

    kept = [lens for lens in lenses if lens not in skipped]
    return {
        "lenses": kept,
        "skipped": {lens: gate for lens, gate in skipped.items() if lens in lenses},
    }


def _git_diff(args: list[str]) -> str:
    completed = subprocess.run(
        [
            "git",
            "-c",
            "diff.relative=false",
            "-c",
            "core.quotePath=false",
            "diff",
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--since",
        metavar="REF",
        help="review range REF...HEAD; omit for uncommitted changes (unstaged + staged)",
    )
    args = parser.parse_args(argv)

    ranges = [[f"{args.since}...HEAD"]] if args.since else [[], ["--cached"]]
    try:
        name_lines = "".join(_git_diff(["--name-status", *r]) for r in ranges)
        numstat = "".join(_git_diff(["--numstat", *r]) for r in ranges)
        patch = "".join(_git_diff(["--no-color", *r]) for r in ranges)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"ERROR: git diff failed: {error}", file=sys.stderr)
        return 1
    changes = name_status.evaluate(name_lines.splitlines())
    files = list(dict.fromkeys(f["path"] for f in changes["files"]))
    result = required_roster(
        files, changes["added"], numstat, patch, root=str(Path.cwd())
    )
    if result is None:
        print("ERROR: the lens roster could not be computed", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
